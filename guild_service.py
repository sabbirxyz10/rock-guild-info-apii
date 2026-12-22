import json
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

from major_login import (BD_IP, BP_FALLBACK_REGIONS, CLUSTER_CLIENT, REGION_IP,
                         SUPPORTED_REGIONS, MajorLogin, cluster_of,
                         normalize_region)
from proto import encrypt_block, field_varint, parse_deep, raw_string, read_fields


class GuildNotFound(ValueError):
    pass


class UpstreamError(RuntimeError):
    pass


def _fmt_ts(ts):
    if not ts or not isinstance(ts, int) or ts <= 0:
        return None
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    except Exception:
        return None


def _str_field(fields, fid):
    v = fields.get(fid)
    if isinstance(v, (bytes, bytearray)):
        return bytes(v).decode("utf-8", "ignore")
    return v if isinstance(v, str) else ""


def _int_field(fields, fid, default=0):
    v = fields.get(fid)
    return v if isinstance(v, int) else default


class GuildService:
    def __init__(self):
        self.login = MajorLogin()
        self.client = self.login.client

    def _post(self, session, region, endpoint, raw):
        base = (session.get("server_url") or CLUSTER_CLIENT[cluster_of(region)]).rstrip("/")
        ip = REGION_IP.get(region, BD_IP)
        headers = {"User-Agent": "UnityPlayer/2018.4.12f1 (UnityWebRequest/1.0, libcurl/8.5.0-DEV)",
                   "Accept": "*/*", "Accept-Encoding": "deflate, gzip",
                   "Authorization": f"Bearer {session['jwt']}",
                   "X-Forwarded-For": ip, "X-Real-IP": ip,
                   "Content-Type": "application/x-www-form-urlencoded",
                   "ReleaseVersion": "OB56", "X-GA": "v1 1",
                   "X-GA-SV": str(int(time.time())),
                   "X-Unity-Version": "2018.4.12f1",
                   "Host": base.replace("https://", "")}
        return self.client.post(f"{base}/{endpoint}", headers=headers,
                                content=encrypt_block(raw))

    def _fetch_clan_raw(self, guild_id, region):
        # BD/PK/SG/ID/TH/TW guilds live on the BP cluster. If the requested
        # region cannot log in directly, fall back to other BP-cluster
        # region logins. Note: current fixed account is IND-registered, so
        # BP fallbacks may not succeed — kept for resilience.
        candidates = [region]
        if cluster_of(region) == "BP":
            candidates += [r for r in BP_FALLBACK_REGIONS if r != region]
        # Try candidate regions' accounts in parallel; first login wins.
        sessions = {}
        last_error = None
        with ThreadPoolExecutor(max_workers=len(candidates)) as pool:
            futures = {pool.submit(self.login.get_session, r): r
                       for r in candidates}
            for fut in as_completed(futures):
                r = futures[fut]
                try:
                    sessions[r] = fut.result()
                except Exception as e:
                    last_error = e
        for account_region in candidates:
            session = sessions.get(account_region)
            if session is None:
                continue
            raw = field_varint(1, guild_id)
            r = self._post(session, region, "GetClanInfoByClanID", raw)
            if r.status_code in (401, 403) or not r.content:
                try:
                    session = self.login.get_session(account_region,
                                                     force_refresh=True)
                except Exception as e:
                    last_error = e
                    continue
                r = self._post(session, region, "GetClanInfoByClanID", raw)
            if b"CLAN_NOT_FOUND" in r.content or r.status_code == 400:
                # A BP-cluster session answering not-found is authoritative
                # for BP guilds; only trust it from the requested region or
                # a session whose server is the BP client.
                base = (session.get("server_url") or "").rstrip("/")
                if account_region == region or base == CLUSTER_CLIENT["BP"]:
                    raise GuildNotFound(
                        f"Guild ID {guild_id} not found on {region} server.")
                continue
            if r.status_code != 200 or not r.content:
                last_error = UpstreamError(
                    f"Garena guild lookup failed ({region}, HTTP {r.status_code}).")
                continue
            return session, read_fields(r.content)
        raise UpstreamError(
            f"Could not log in to check the {region} server: {last_error}")

    def _player_brief(self, session, region, uid):
        try:
            r = self._post(session, region, "GetPlayerBriefInfo", field_varint(1, int(uid)))
            if r.status_code != 200 or not r.content:
                return {"name": None, "uid": str(uid), "level": None, "likes": None}
            parsed = parse_deep(r.content)
            info = parsed.get(1, {}) if isinstance(parsed.get(1), dict) else {}
            if not info:
                return {"name": None, "uid": str(uid), "level": None, "likes": None}
            name = raw_string(r.content, 1, 3) or (info.get(3) if isinstance(info.get(3), str) else "")
            # Basic info only: name, UID, level, likes.
            return {
                "name": name or None,
                "uid": str(uid),
                "level": info.get(6) or None,
                "likes": info.get(21) or None,
            }
        except Exception:
            return {"name": None, "uid": str(uid), "level": None, "likes": None}

    def lookup_guild(self, guild_id, region=None):
        wanted = normalize_region(region)
        if region and not wanted:
            raise ValueError(
                f'Unknown region "{region}". Supported: {", ".join(SUPPORTED_REGIONS)}')
        if wanted:
            return self._lookup_on_region(guild_id, wanted)
        # Automatic region check: try IND -> BD -> BR. The fixed account
        # is IND-registered, so IND is the primary server; BD and BR are
        # checked as fallbacks if the guild isn't found on IND.
        not_found = []
        upstream_errors = []
        for reg in ("IND", "BD", "BR"):
            try:
                return self._lookup_on_region(guild_id, reg)
            except GuildNotFound as e:
                not_found.append(str(e))
            except Exception as e:
                upstream_errors.append(f"{reg}: {e}")
        if upstream_errors and len(not_found) < 3:
            raise UpstreamError(
                "Guild lookup failed on some servers ("
                + "; ".join(upstream_errors) + "). Please try again.")
        raise GuildNotFound(
            f"Guild ID {guild_id} not found on any server (IND, BD, BR).")

    def _lookup_on_region(self, guild_id, region):
        session, f = self._fetch_clan_raw(guild_id, region)

        name = _str_field(f, 2)
        created_ts = _int_field(f, 3)
        captain_uid = _int_field(f, 4)
        level = _int_field(f, 5)
        capacity = _int_field(f, 6)
        member_count = _int_field(f, 7)
        entry_min_level = _int_field(f, 8)
        entry_type = _int_field(f, 9)
        slogan = _str_field(f, 12)
        guild_region = _str_field(f, 13) or region
        misc_raw = _str_field(f, 14)
        vice_raw = _str_field(f, 15)
        area_id = _int_field(f, 16)
        deputy_uid = _int_field(f, 17)
        badge_id = _int_field(f, 33)
        glory = _int_field(f, 36)
        weekly_glory = _int_field(f, 37)
        frame_id = _int_field(f, 41)

        tags = []
        misc = None
        if misc_raw:
            try:
                misc = json.loads(misc_raw)
                if isinstance(misc, dict) and isinstance(misc.get("tags"), list):
                    tags = misc["tags"]
            except Exception:
                misc = misc_raw

        vice_uids = []
        if vice_raw:
            try:
                parsed_vice = json.loads(vice_raw)
                if isinstance(parsed_vice, list):
                    vice_uids = [int(v) for v in parsed_vice if str(v).isdigit()]
            except Exception:
                vice_uids = []

        mapped = {1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13, 14, 15, 16, 17, 33, 36, 37, 41}
        extra = {}
        for fid in sorted(f):
            if fid in mapped:
                continue
            v = f[fid]
            if isinstance(v, (bytes, bytearray)):
                v = bytes(v).decode("utf-8", "ignore")
            if v in ("", None):
                continue
            extra[f"field_{fid}"] = v

        slots_remaining = max(capacity - member_count, 0) if capacity else None
        age_days = None
        if created_ts:
            age_days = max(int((time.time() - created_ts) // 86400), 0)

        leader = self._player_brief(session, region, captain_uid) if captain_uid else None
        vice_captains = [self._player_brief(session, region, uid)
                         for uid in vice_uids[:10]]
        deputy = self._player_brief(session, region, deputy_uid) if deputy_uid else None

        return {
            "status": "success",
            "guild": {
                "name": name or None,
                "guild_id": str(_int_field(f, 1) or guild_id),
                "level": level or None,
                "glory": glory,
                "glory_formatted": f"{glory:,}",
                "honor_point": glory,
                "weekly_glory": weekly_glory,
                "weekly_glory_formatted": f"{weekly_glory:,}",
                "members": {
                    "member_count": member_count,
                    "capacity": capacity or None,
                    "slots_full": member_count,
                    "slots_remaining": slots_remaining,
                    "members_formatted": f"{member_count}/{capacity}" if capacity else None,
                },
                "slogan": slogan or None,
                "region": guild_region,
                "server": region,
                "created_at": _fmt_ts(created_ts),
                "created_timestamp": created_ts or None,
                "guild_age_days": age_days,
                "entry": {
                    "entry_type": entry_type or None,
                    "entry_type_name": {1: "manual", 2: "automatic"}.get(entry_type),
                    "min_level": entry_min_level or None,
                },
                "avatar": {
                    "badge_id": badge_id or None,
                    "frame_id": frame_id or None,
                },
                "tags": tags,
                "misc": misc,
                "area_id": area_id or None,
                "captain_uid": str(captain_uid) if captain_uid else None,
                "vice_captain_uids": [str(u) for u in vice_uids],
                "deputy_captain_uid": str(deputy_uid) if deputy_uid else None,
            },
            "leader": leader,
            "vice_captains": vice_captains,
            "deputy_captain": deputy,
            "extra_fields": extra,
            "developer": {
                "name": "@ROCKDEVELOPERbot",
                "telegram": "https://t.me/rocklikegroup",
            },
        }
