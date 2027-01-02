# ReqManage v1.0.15

Patch release: a malformed factory ID on self-registration or on
admin factory reassignment now shows the clear "factory does not
exist" message instead of a raw Python `int()` error. No feature
or database schema changes.

## Changes

- A non-numeric `factory_id` on registration is now treated as
  "工厂不存在" (the factory does not exist), instead of flashing
  the uncaught `int()` conversion message.
- A non-numeric `factory_id` when an admin reassigns a user's
  factory now raises the same clear message and leaves the
  user's current factory unchanged, instead of flashing the raw
  `int()` error.
- Valid numeric factory IDs still work exactly as before.
- New `tests/test_register_factory_arg.py` covering the
  malformed and valid paths.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine yet.
