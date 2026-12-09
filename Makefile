# Host requirements (Ubuntu 24.04): see the "Host packages" step in
# .github/workflows/ci.yml.
.PHONY: all build initramfs test scenarios matrix clean

all: build initramfs scenarios

build:
	./build/build.sh

initramfs:
	./build/mkinitramfs.sh

test:
	python3 -m pytest -q tests

scenarios: initramfs
	python3 harness/run.py scenarios

matrix: initramfs
	python3 harness/run.py matrix --reps 3

clean:
	rm -rf out src
