# The gateway: a static Go binary on a small image with git (for git_log).
FROM golang:1.27-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /gateway ./cmd/gateway

FROM alpine:3
# The repository is mounted read-only and owned by another user: tell git
# it is safe to read.
RUN apk add --no-cache git && git config --system safe.directory /repo
COPY --from=build /gateway /usr/local/bin/gateway
USER nobody
ENV GATEWAY_ADDRESS=0.0.0.0:8080 REPO_DIR=/repo
EXPOSE 8080
HEALTHCHECK --interval=2s --retries=15 \
    CMD wget -q -O /dev/null http://127.0.0.1:8080/healthz || exit 1
ENTRYPOINT ["gateway"]
