# Product Development specification workflow

Publishes one content-only NuGet package per validated main-branch Product Definition commit in an `application-*-project` repository. The publishing job runs in the caller's repository, uses its GitHub token, and does not execute repository code or require AO tooling.

```yaml
  publish:
    needs: validate
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    permissions:
      contents: read
      packages: write
    uses: silvester-io-workflows/workflow-product-development-spec/.github/workflows/publish.yaml@v1
    with:
      revision: ${{ github.sha }}
```

For a same-workflow token-driven merge, call this workflow after that merge with the successful merge response's exact commit SHA. A push caused by GITHUB_TOKEN does not start another push workflow. Never publish PR head commits. Configure the caller's validation and merging so only validated main history can be published.

## Package contract (formatVersion 1)

- ID: `Ao.<owner>.<repository>.ProductDefinition`.
- Stable version: `1.0.<first-parent commit count>` (main must not be rewritten). This orders versions by source history, even if an older CI run finishes late. A retry of the same commit uses the same version and verifies the registry payload after publishing or a version conflict.
- `project/`: every regular tracked file, read from Git blobs without newline conversion.
- `specifications/manifest.json`: package ID/version, full source repository and commit, SHA-256 for each payload file, and suite objects with ID, canonical path, SHA-256 and executable SHA-256.
- `specifications/<suiteId>.feature`: exact executable feature. Checkpoint annotations are stripped only from step suffixes, with replay tags added to affected scenarios. If transformed, the original is also present at `specifications/<suiteId>.canonical.feature`; the original is always present in `project/`.
- No assemblies, dependencies, MSBuild targets or executable build assets.

Consumers must verify metadata, hashes and suite declarations, and pin the resolved version for an evaluation. The package's GitHub registry must grant read access to consuming implementation repository workflows and AO's existing read credential. Use an exact-version package reference with GeneratePathProperty and link the appropriate feature.

Run packaging regression tests with `python -m pip install PyYAML==6.0.3` and `python test_workflow.py -v`.
