# buf runs in Docker so contributors only need Docker to regenerate code.
BUF_VERSION := 1.75.0
BUF := docker run --rm --user $(shell id -u):$(shell id -g) \
	-e BUF_CACHE_DIR=/tmp/buf-cache \
	-v $(CURDIR):/workspace -w /workspace \
	bufbuild/buf:$(BUF_VERSION)

.PHONY: proto proto-lint

## proto: lint the contract and regenerate Go and Python code
proto: proto-lint
	$(BUF) generate

## proto-lint: check the contract against buf's style rules
proto-lint:
	$(BUF) lint
