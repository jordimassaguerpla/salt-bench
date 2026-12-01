FROM python:3.13-slim

RUN apt-get update && apt-get install -y \
    git \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /testbed

RUN git init \
    && git remote add origin https://github.com/saltstack/salt.git \
    && git fetch --depth 1 origin 3e1494c9f53ef67c27036f3106b33d1fab411805 \
    && git checkout --detach FETCH_HEAD \
    && git remote remove origin

RUN pip install \
    -r requirements/static/ci/py3.13/linux.lock

RUN pip install --no-deps --no-build-isolation -e .

CMD ["/bin/bash"]

