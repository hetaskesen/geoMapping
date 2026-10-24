FROM python:3.11-slim-bookworm
RUN apt-get update && apt-get install -y --no-install-recommends \
    autoconf automake build-essential curl git libtool pkg-config ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# libpostal downloads several GB of model data during this build.
RUN git clone --depth 1 https://github.com/openvenues/libpostal /tmp/libpostal \
    && cd /tmp/libpostal && ./bootstrap.sh \
    && ./configure --datadir=/usr/local/share --disable-sse2 \
    && make -j2 && make install && ldconfig && rm -rf /tmp/libpostal
WORKDIR /app
COPY location_poc/requirements.txt /app/location_poc/requirements.txt
RUN pip install --no-cache-dir -r location_poc/requirements.txt \
    && python -m spacy download en_core_web_sm
COPY location_poc /app/location_poc
ENTRYPOINT ["python", "-m", "location_poc"]
