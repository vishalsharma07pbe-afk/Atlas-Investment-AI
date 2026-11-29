# Official AMFI scheme-document identity acquisition

The existing opt-in TER collector accepts a manual crosswalk. If that file is
absent, it can automatically fetch and extract exact Direct Growth identifiers
from explicitly authorized AMFI Scheme Summary PDF links. No fund-name joins,
inferred AMC identifiers or guessed document paths are used.

## Authorization and configuration

The existing `ATLAS_MF_AMFI_TER_AUTO_ENABLED=true` and
`MARKET_DATA_USAGE_RIGHTS_CONFIRMED=true` permissions remain mandatory. Set them
only if the applicable publisher terms permit your intended automated use.

Place `amfi-ssd-sources.json` in the existing mounted fund-evidence directory
(`data/fund-evidence` for the default local deployment). Schema:

```json
{
  "schema": "AMFI-SSD-SOURCES-1",
  "authorization_attested": true,
  "sources": []
}
```

The empty list is illustrative, not an enabled manifest. Each actual entry
must contain the numeric publisher `amc_id` and the exact verified AMFI
`url` of its Scheme Summary PDF. The operator must verify both against the
publisher's scheme directory before authorizing the source. No new network
requests occur when the manifest is absent or invalid. A valid manual
`amfi-ter-crosswalk.json` remains authoritative; an invalid manual file is
not silently bypassed.

## Operation and limitations

- Only HTTPS portal.amfiindia.com/spages/SSD_<numeric id>.pdf links, no redirects,
  credentials or query strings.
- A shared 15-minute publisher request budget covers document and TER requests.
  Publisher failures retain cooldowns including Retry-After.
- The PDF worker has bounded time, memory, page count and input size. Only
  exact labelled Direct Growth ISIN and AMFI code, and the scheme-level SEBI
  code, are admitted. Unsupported layouts and duplicate identities are withheld.
- Mappings are stored in the existing local NAV SQLite database; the source hash
  and capture time are retained. The existing AMFI TER parser still requires
  the exact publisher AMC ID and NSDLSchemeCode, current TER date and reconciled
  cost components. Final matching still requires the official NAV catalog's
  exact scheme code and ISIN. This is research context, not a verified
  investment recommendation.
- The official scheme-directory discovery endpoint and real PDF extraction
  have not yet been verified in the deployed runtime. The current implementation
  requires an authorized link list, not a manually transcribed scheme crosswalk.
  Do not claim automatic all-fund discovery or successful live TER coverage
  until the recovery audit reports actual matched evidence.

### Automatic directory leads when no explicit manifest is supplied
When both the official TER collector and existing secondary disclosure collector are authorized, use the public AMC_ID/MF_ID directory at https://github.com/captn3m0/india-mutual-funds-info/blob/main/amfi_funds.csv solely as a bounded secondary discovery index. The documented secondary disclosure fund-document ID is joined exactly, not by name, to that directory and the current AMFI NAV code and ISIN. The published AMFI SSD archive filename convention locates a candidate PDF; the parser must independently confirm its exact Direct Growth code, ISIN and SEBI scheme code before any official TER row can match. Directory and document requests share the existing 15-minute budget; no guessed IDs, provider bypass, or secondary expense figures are treated as official. Manual authorized crosswalks and document manifests retain precedence. Core categories are interleaved. The live availability of the secondary directory and official PDF layout is unverified until local acquisition succeeds.

Automatic document discovery uses the same current exact AMFI Direct Growth identity observations as the existing backend fund historical-watch research path. A scheduled local-only refresh stores at most 40 validated identities per core category, with a six-hour freshness bound. It does not depend on the independent Python NAV search catalog; secondary disclosure, directory, official PDF and official TER matches are still required. Diagnostics distinguish cached identity count, directory acquisition status and matched document leads. No additional publisher requests or bypass of cooldowns.
