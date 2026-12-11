<picture>
  <source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/banner_light.png">
  <source media="(prefers-color-scheme: dark)" srcset="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/banner_dark.png">
  <!-- Default fallback -->
  <img alt="Header" width="100%" src="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/banner_light.png">
</picture>

# OpenInvento - Selfhosted Inventory Manager

[![Release](https://img.shields.io/github/v/release/openinvento/openinvento)](https://github.com/openinvento/openinvento/releases/latest) 
[![Build](https://github.com/openinvento/openinvento/actions/workflows/docker.yml/badge.svg)](https://github.com/openinvento/openinvento/actions/workflows/docker.yml) 
[![Python](https://img.shields.io/badge/python-%3E%3D3.11-blue)](https://www.python.org/) 
[![Stars](https://img.shields.io/github/stars/openinvento/openinvento?style=social)](https://github.com/openinvento/openinvento/stargazers)
![GHCR Total downloads](https://ghcr-badge.elias.eu.org/shield/openinvento/openinvento/openinvento)
[![As seen on Open Source Alternatives](https://www.opensourcealternatives.to/badge-osa.svg)](https://www.opensourcealternatives.to)


## Quick Links

<p align="left">
  <a href="https://openinvento.github.io/landingpage/">
    <img src="https://img.shields.io/badge/🌐_Landing_Page-openinvento.github.io-2ea44f?style=for-the-badge" alt="Landing Page">
  </a>
  <a href="https://openinvento.github.io/docs/">
    <img src="https://img.shields.io/badge/📚_Documentation-Open_Docs-0969da?style=for-the-badge" alt="Documentation">
  </a>
</p>

## Features
- Self-hosted inventory management system
- Simple and intuitive user interface
- Support for article images and attachments
- User management and shared inventories
- Very flexible and customizable inventory structure (custom fields, categories, etc.)
- Easy installation with Docker
- QR and Barcode Support

## Screenshots

Here are some example screenshots:

### Desktop Views

<p align="center">
  <img src="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/screenshots/start_screen.png" width="45%" alt="Start Screen" />
  <img src="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/screenshots/areas_screen.png" width="45%" alt="Areas Overview" />
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/screenshots/areadetail_screen.png" width="45%" alt="Area Details" />
  <img src="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/screenshots/article_screen.png" width="45%" alt="Article Details" />
</p>

---

### Mobile Views

<p align="center">
  <img src="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/screenshots/start_mobile_screen.png" width="30%" alt="Start Screen Mobile" />
  &nbsp;&nbsp;&nbsp;&nbsp;
  <img src="https://raw.githubusercontent.com/openinvento/openinvento/refs/heads/main/assets/screenshots/areas_mobile_screen.png" width="30%" alt="Areas Mobile" />
</p>

# Installation and updating
Follow the instructions in the [documentation](https://openinvento.github.io/docs/docs/setup-installation/docker) to install OpenInvento.

## IPv4 and IPv6

The container listens on IPv4 and IPv6. If the environment has no IPv6, it starts with IPv4 only and logs a warning.

- `TRUSTED_PROXY_IPS` takes IPv4 and IPv6 addresses and networks as `address` or `address/prefix`, separated by commas. The default is `127.0.0.1,::1`. An invalid entry stops the start-up with a message that names it. Host names, zone ids such as `%eth0` and netmask forms are not accepted. An IPv4-mapped address such as `::ffff:10.0.0.1` is used as `10.0.0.1`. An IPv4-mapped network such as `::ffff:192.0.2.0/120` is rejected. Use the IPv4 network instead, for example `192.0.2.0/24`.
- Earlier versions passed any entry on to nginx, so a host name such as `traefik` worked. nginx resolves a name once at start-up. If the proxy container later gets another address, the old address stays trusted. Use the network of the proxy instead, for example the subnet from `docker network inspect <project>_default`.
- The application server listens on the loopback of the container only (`127.0.0.1` and `::1`). Only nginx on port 80 is reachable from the network. Earlier versions also answered on port 8000 on every address. Direct access to port 8000 from other containers no longer works, so send requests to port 80.
- The health check makes one request to `http://localhost/api/health`. It passes when the application answers over IPv4 or IPv6, so it does not test both families. It sends the first host of `ALLOWED_HOSTS` as the Host header when you set that variable, and it ignores `HTTP_PROXY`.
- The container network needs IPv6 for IPv6 clients. See the documentation of your container engine.

Publish the port with the IPv6 wildcard. With Podman, this serves IPv4 and IPv6 clients on the host. Test the port mapping with your own engine, because engines differ here.

```sh
docker run -d --name openinvento \
  -p "[::]:8080:80" \
  -e APP_URL=https://inventory.example.com \
  -e TRUSTED_PROXY_IPS="127.0.0.1,::1,2001:db8::/32" \
  -v openinvento-data:/data \
  ghcr.io/openinvento/openinvento:latest
```

The example shows only the settings that matter for IPv6. Add the other required settings from `docker-compose.yml`.

In Compose, use the same notation for the port. `2001:db8::/32` is a documentation prefix. Replace it with the network of your reverse proxy.

```yaml
services:
  openinvento:
    ports:
      - "[::]:8080:80"
    environment:
      TRUSTED_PROXY_IPS: 127.0.0.1,::1,2001:db8::/32
```


# Configuration and Environment Variables
For a complete list of configuratin options and environment variables, please refer to the [documentation](https://openinvento.github.io/docs/docs/setup-installation/configuration).



## Fair-Code & License
OpenInvento is Source-Available and completely free for personal, educational, and non-commercial use.

**Why this license?** 
We want to keep this project independent. This license ensures that large corporations and cloud providers cannot simply take OpenInvento, package it as a paid commercial service, and profit from my work without giving anything back. 
