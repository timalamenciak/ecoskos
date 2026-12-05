PY ?= python3
VERSION ?=

.PHONY: validate fmt export release clean

validate:
	$(PY) scripts/ecoskos.py validate

fmt:
	$(PY) scripts/ecoskos.py fmt

export:
	$(PY) scripts/ecoskos.py export $(if $(VERSION),--version $(VERSION),)

release:
	@test -n "$(VERSION)" || (echo "Usage: make release VERSION=0.2.0" && exit 1)
	$(PY) scripts/ecoskos.py export --version $(VERSION)
	@echo "Now: update CHANGELOG.md, commit, then: git tag v$(VERSION) && git push --tags"

clean:
	rm -rf build
