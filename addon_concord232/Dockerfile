# https://developers.home-assistant.io/docs/add-ons/configuration#add-on-dockerfile
ARG BUILD_FROM
FROM $BUILD_FROM

# jq is used by run.sh to read /data/options.json
RUN apk add --no-cache jq

# Install directly from the GitHub repo so local fixes are always included.
# BUILD_VERSION (the app version, passed by the Supervisor) busts Docker's
# layer cache on each release so the latest code is always fetched.
ARG BUILD_VERSION
RUN echo "concord232 app ${BUILD_VERSION}" && \
    pip3 install --no-cache-dir \
    "https://github.com/Mographable/concord232/archive/refs/heads/main.tar.gz"

COPY run.sh /
RUN chmod a+x /run.sh

CMD ["/run.sh"]
