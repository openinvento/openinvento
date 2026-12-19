# Deployment

OpenInvento runs as a single container. Keep `/data` on persistent storage and
configure the public browser URL correctly. **`APP_URL` must match the URL you
open in your browser**, including `http://` or `https://` and any non-default
port. Behind a reverse proxy, use the external URL. A mismatch causes CSRF
checks to fail. For multiple browser origins, configure `APP_URLS` instead of
`APP_URL`.

Set a unique, long random `SECRET_KEY` and a strong initial administrator
password before first startup. Do not use the example placeholders as secrets.

## Docker

1. Copy the root [`docker-compose.yml`](../docker-compose.yml) and [`.env.example`](../.env.example) to your deployment directory.
2. Set `APP_URL`, `SECRET_KEY`, and `INIT_ADMIN_PASSWORD` in `.env`, then run `docker compose up -d`.
3. Open the configured `APP_URL`.

The compose file defaults to the `latest` image tag. Pin `OPENINVENTO_VERSION`
to a release version such as `1.2.3` when you want a fixed version.

## Home Assistant App

1. Install the OpenInvento Home Assistant App using the Home Assistant App instructions in the project documentation.
2. Configure its public URL, initial administrator credentials, and secret as requested by the app configuration.
3. Open the configured `APP_URL`; it must match the browser URL exactly or CSRF checks will fail.

The Home Assistant App definition is maintained separately from this repository.

## CasaOS

1. Add the compose template from [`deploy/casaos/docker-compose.yml`](../deploy/casaos/docker-compose.yml) in CasaOS.
2. Set `SECRET_KEY` and `INIT_ADMIN_PASSWORD` to strong values, and set `APP_URL` to the URL users will open.
3. Start the app and open that exact URL in the browser. The template stores data in `/DATA/AppData/openinvento/data`.

`APP_URL` must include the scheme and any non-default port. Reverse proxy users
should use the proxy's external URL; a mismatch causes CSRF checks to fail.

## Unraid

1. Add [`deploy/unraid/openinvento.xml`](../deploy/unraid/openinvento.xml) as an Unraid Docker template.
2. Set `APP_URL`, `SECRET_KEY`, and `INIT_ADMIN_PASSWORD`; replace the visible secret placeholders.
3. Keep the `/data` host path persistent, apply the template, and open the configured browser URL.

`APP_URL` must exactly match the browser URL, including scheme and port, or
CSRF checks will fail.

## Umbrel

1. Copy the source templates from [`deploy/umbrel/`](../deploy/umbrel/) into the future community store repository.
2. Replace `STORE_ID` with the store identifier, update the pinned image version in `docker-compose.yml` to the intended release, and configure secrets and `APP_URL`.
3. Install through that community store and access the app using the configured URL.

The compose template pins an OpenInvento release tag. Each published release
automatically opens a pull request to update the Umbrel manifest version and
image tag; merge it before copying the template into the community store.
Release builds publish the fixed version tag as well as `latest`. `APP_URL`
must match the exact URL opened in the browser or CSRF checks will fail.

## TrueNAS SCALE

1. Open **Apps → Discover → Custom App**, enter a name, and choose the YAML editor.
2. Paste the ready-to-use compose example from [`deploy/truenas/README.md`](../deploy/truenas/README.md), selecting a persistent dataset path and setting secrets.
3. Deploy the app, then open the URL configured in `APP_URL`.

`APP_URL` must be the full URL users open, including scheme and non-default
port, or reverse proxy URL. A mismatch causes CSRF checks to fail.
