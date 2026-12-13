.PHONY: run test check flatpak

run:
	./bin/moodlanket

test:
	python3 -m unittest discover -s tests -v

check: test
	python3 -m compileall -q moodlanket tests windows_launcher.py

flatpak:
	./scripts/build-flatpak.sh "$(CURDIR)/Moodlanket.flatpak"
