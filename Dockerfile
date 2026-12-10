FROM golang:1.27.1-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY . .

ARG VERSION=dev
ARG COMMIT=unknown
ARG BUILD_TIME=unknown

RUN CGO_ENABLED=0 GOOS=linux GOARCH=amd64 \
    go build -trimpath \
    -ldflags="-s -w -X main.version=${VERSION} -X main.commit=${COMMIT} -X main.buildTime=${BUILD_TIME}" \
    -o /out/type-center ./cmd/type-center

FROM alpine:3.22
RUN apk add --no-cache ca-certificates \
    && adduser -D -H -u 10001 app
USER app
COPY --from=build /out/type-center /usr/local/bin/type-center
# Compatibility for existing Compose command/entrypoint overrides.
USER root
RUN ln -s /usr/local/bin/type-center /usr/local/bin/x-type-center
USER app
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/type-center"]
CMD ["server"]
