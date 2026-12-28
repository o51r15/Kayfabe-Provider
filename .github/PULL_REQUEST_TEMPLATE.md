<!-- Delete any section that doesn't apply. A three-line fix doesn't need a filled-in form. -->

## What this changes

<!-- One or two sentences. What was wrong, or what's new. -->

## How you reproduced it

<!-- The show, the air date, the endpoint, the Plex version. Selftest and /health output are safe to paste. -->

## Checklist

- [ ] `python3 tests/test_provider.py` passes
- [ ] A test was added that fails without this change, if it's a bug fix
- [ ] No text from a recap is stored, logged, sent or in the tests
- [ ] An upstream failure still returns 5xx or 404, never an empty 200
- [ ] Docs updated if behaviour or configuration changed. The wiki is a
      separate repository, so note here what needs changing there

## Anything else

<!-- Trade-offs you made, things you weren't sure about. -->
