# Live reading's server (SPEC sections 9 and 10): one image for Cloud Run and for anywhere else that runs linux/amd64,
# the only Linux chip requirements.txt pins. The pages in web/ are not in it: they are static files.
#
#   docker build --platform linux/amd64 -t doc-extract:local .
#   docker run --rm -p 127.0.0.1:8080:8080 doc-extract:local      (answers "off" until LIVE_READING=on)
#
# Give it 1 GiB: four readings at once ran out of 512 MB. Outside Cloud Run, keep the day's counts in a file that
# outlives the container: -v doc-extract-data:/data -e LIVE_DB=/data/live.db
#
# The settings are listed at the top of doc_extract/serve.py. BOT_CHECK=local lets in anyone who can reach the port:
# keep the port on this machine, as above.
FROM python:3.15.2-slim@sha256:3c5426211a36454d7a58b31e306cfefaac2c63b016e9f1a067b652ec602a4d15

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --require-hashes --no-deps --only-binary=:all: -r requirements.txt
COPY doc_extract/ doc_extract/
COPY config/ config/
COPY examples/hard.json examples/
COPY examples/files/hard/ examples/files/hard/
RUN python -m compileall -q doc_extract
RUN mkdir /data && chown 10001 /data

ENV HOST=0.0.0.0 PORT=8080 PYTHONUNBUFFERED=1
USER 10001
CMD ["python", "-m", "doc_extract.serve"]
