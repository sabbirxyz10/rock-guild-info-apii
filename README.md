# Guild Information API

Free Fire guild (clan) information API. Give a guild ID, get all guild
information as JSON: name, level, glory, weekly glory, members, slots full,
slots remaining, slogan, region, created date, entry type and minimum level,
badge/frame avatar IDs, tags, area ID, plus leader, vice captains and
deputy captain with basic info only (name, UID, level, likes), and any
extra fields Garena returns.

## Endpoint

```
GET /guild?id={guild_id}
GET /guild?id={guild_id}&region=BD
```

Example: `/guild?id=3108525374`

- `id` — Guild ID (required)
- `region` — optional: BD, IND, PK, SG, ID, ME, CIS, TH, EU, US, SAC, LK,
  VN, BR, NA, TW, NP. Without it, the API auto-searches BD -> IND -> BR.

Errors: invalid/missing ID `400`, guild not found `404`, upstream failure
`502` — all JSON.

## Project structure

```
app.py            HTTP server + /guild endpoint (Vercel entry)
guild_service.py  Guild lookup + JSON mapping
major_login.py    Guest account from external generator API + MajorLogin JWT
proto.py          Protobuf encode/decode + AES
requirements.txt
vercel.json
```

## Run locally

```
pip install -r requirements.txt
python app.py
http://localhost:8000/guild?id=3108525374
```

## Deploy on Vercel

Import this folder/zip into Vercel and deploy. No environment variables are
required. Guest accounts come from the external generator API
`https://guest-acc-generator-ob56.vercel.app/gen?count=1&region={region}`
(called with the region being tried, so region is set automatically; without
a `region` parameter the API auto-searches BD -> IND -> BR). If an account
does not work, another account is fetched from the generator API and retried
automatically. There is no guest-account generator inside this project.
Optionally set `GUEST_GENERATOR_URL` to use a different generator endpoint.

Note: Garena does not return the full member list to a guest lookup, so the
API returns member count/slots plus leader, vice captains and deputy captain
info. Any other scalar fields Garena returns are included under
`extra_fields` so nothing is lost.

Developer: Tribhuj Bhai — https://t.me/dev_xyz1
