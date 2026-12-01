FROM python:3.13-slim

RUN apt-get update && apt-get install -y \
    git \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /testbed

RUN git init \
    && git remote add origin https://github.com/saltstack/salt.git \
    && git fetch --depth 1 origin c955ae493ce33bca359e37248a993e2c38371a63 \
    && git checkout --detach FETCH_HEAD \
    && git remote remove origin

RUN pip install \
    -r requirements/static/ci/py3.13/linux.lock

RUN pip install --no-deps --no-build-isolation -e .

CMD ["/bin/bash"]

