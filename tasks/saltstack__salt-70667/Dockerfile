FROM python:3.13-slim

RUN apt-get update && apt-get install -y \
    git \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /testbed

RUN git init \
    && git remote add origin https://github.com/saltstack/salt.git \
    && git fetch --depth 1 origin 32b1c134ca9c7d6b36483ce51f383dfe40b3c73a \
    && git checkout --detach FETCH_HEAD \
    && git remote remove origin

RUN pip install \
    -r requirements/static/ci/py3.13/linux.lock

RUN pip install --no-deps --no-build-isolation -e .

CMD ["/bin/bash"]

