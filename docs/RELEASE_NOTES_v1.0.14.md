# ReqManage v1.0.14

Patch release: replying to a comment with a malformed parent ID now
shows the clear "comment does not exist" message instead of a raw
Python `int()` error. No feature or database schema changes.

## Changes

- A non-numeric `parent_id` on comment reply is now treated as
  "回复的评论不存在" (the replied-to comment does not exist),
  instead of flashing the uncaught `int()` conversion message.
- Valid numeric parent IDs still reply exactly as before.
- New `tests/test_comment_parent_arg.py` covering the malformed
  and valid paths.

## Notes

- The packaged Windows `.exe` is built by GitHub Actions; it has
  not been run on a real Windows machine yet.
