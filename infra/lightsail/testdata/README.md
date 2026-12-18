# T1-03 throwaway env example (v1)

**No private age keys in git.** Operators generate a local age identity; never commit `AGE-SECRET-KEY-*` or any identity file.

| File | Purpose |
| --- | --- |
| `throwaway.env.example` | Plaintext dummy settings (fake local URLs, `AIDJOBS_DISABLE_SCHEDULER=true`) for docs / local copy-paste into a throwaway `.env` |

Optional local age smoke (identity stays on the operator machine only):

```bash
age-keygen -o ~/aidjobs-throwaway-age-identity.txt   # private — do not commit
# public line is printed to stderr / file comment; encrypt with:
age -r '<age1...from-keygen>' \
  -o /tmp/throwaway.env.age \
  infra/lightsail/testdata/throwaway.env.example

bash infra/lightsail/decrypt-env.sh \
  --identity ~/aidjobs-throwaway-age-identity.txt \
  --ciphertext /tmp/throwaway.env.age \
  --output /tmp/aidjobs-throwaway.env \
  --check AIDJOBS_DB_URL AIDJOBS_DISABLE_SCHEDULER
```

v1 does **not** ship a `.env.age` fixture (would require a private key in-repo). Production ciphertext stays off git.