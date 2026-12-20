# TrueNAS SCALE Custom App

1. In TrueNAS, open **Apps → Discover → Custom App**.
2. Enter `OpenInvento` as the application name.
3. Paste the compose YAML below into the YAML editor.
4. Replace `YOUR_TRUENAS_IP` with the TrueNAS address and choose a long random
   value for `SECRET_KEY` and a strong `INIT_ADMIN_PASSWORD`. These are
   placeholders, not real defaults.
5. Save and deploy the app. Open the URL you configured in `APP_URL`.

`APP_URL` must exactly match the URL used in your browser, including `http://`
or `https://` and any non-default port. If you access the app through a reverse
proxy, set it to that external HTTPS URL. A mismatch causes CSRF checks to fail.
Use `APP_URLS` instead of `APP_URL` only when you need multiple browser origins.

```yaml
services:
  openinvento:
    image: ghcr.io/openinvento/openinvento:latest
    restart: unless-stopped
    ports:
      - "8080:80"
    environment:
      APP_URL: "http://YOUR_TRUENAS_IP:8080"
      # Optional comma-separated browser origins. Use APP_URL or APP_URLS, not both.
      APP_URLS: ""
      SECRET_KEY: "REPLACE_WITH_LONG_RANDOM_SECRET"
      DATA_DIRECTORY: /data
      INIT_ADMIN_USERNAME: admin
      INIT_ADMIN_PASSWORD: "REPLACE_WITH_STRONG_PASSWORD"
      CREATE_INIT_ADMIN: "true"
      ENABLE_SIGNUP: "false"
    volumes:
      - /mnt/tank/apps/openinvento:/data
```

Choose a dataset path that exists on your TrueNAS system and is suitable for
persistent application data. The container listens on port 80; the example
publishes it on host port 8080.
