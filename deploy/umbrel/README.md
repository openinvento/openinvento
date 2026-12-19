# Umbrel source template

These are source templates for a future Umbrel community store. Copy them into
that store repository and replace every `STORE_ID` prefix with the store's
actual identifier. Do not add these files to a store repository from this
project.

On each published OpenInvento release, an automated workflow updates the
manifest version and pinned image tag here and opens a pull request. Merge that
version update before copying the templates into the community store. The
image tag matches the exact tag published by the Docker release workflow.
The current template targets OpenInvento `v1.7.0`.
Set `SECRET_KEY` to a long random secret and set `INIT_ADMIN_PASSWORD` before
starting. The visible placeholders are not usable secrets.

`APP_URL` must be the full URL users actually open, including scheme and port
(for example `http://umbrel.local:8080` or a reverse proxy URL). It must match
the browser origin or CSRF checks will fail. If using additional origins,
configure `APP_URLS` instead of `APP_URL`.
