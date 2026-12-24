FROM python:3.12-slim
# Knightmare Server - stdlib only, no pip installs.
# NOTE: ADB-to-stick launch needs adb + LAN reachability; in Docker use
# --network host (Linux) or run the Windows installer for launch support.
# Index/art/UI serving works in any container setup.
WORKDIR /app
COPY arcade.py .
ENV KA_ROM_ROOT=/roms KA_PORT=8790 KA_BIND=0.0.0.0 KA_ART_DIR=/data/art KA_DATA_DIR=/data
VOLUME ["/roms", "/data"]
EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s \
  CMD python -c "import urllib.request;urllib.request.urlopen('http://127.0.0.1:8790/api/health')"
ENTRYPOINT ["python", "arcade.py"]
