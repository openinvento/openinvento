# Umbrel source template

These are source templates for a future Umbrel community store. Copy them into
that store repository and replace every `STORE_ID` prefix with the store's
actual identifier. Do not add these files to a store repository from this
project.

The compose file pins the image to `1.2.3`; update it to the intended published
release tag when preparing a store release. Set `SECRET_KEY` to a long random
secret and set `INIT_ADMIN_PASSWORD` before starting. The visible placeholders
are not usable secrets.

`APP_URL` must be the full URL users actually open, including scheme and port
(for example `http://umbrel.local:8080` or a reverse proxy URL). It must match
the browser origin or CSRF checks will fail. If using additional origins,
configure `APP_URLS` instead of `APP_URL`.
