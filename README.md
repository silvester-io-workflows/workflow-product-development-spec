# Product Development specification workflow

Owns the versioned Product Definition authoring and distribution contract. Validates any `application-*-project` commit without executing repository code or requiring any consumer's CLI. When called with publishing enabled, creates one content-only NuGet package per validated main-branch commit.

```yaml
  validate:
    permissions:
      contents: read
    uses: silvester-io-workflows/workflow-product-development-spec/.github/workflows/publish.yaml@v1
    with:
      revision: ${{ github.event.pull_request.head.sha || github.sha }}

  publish:
    needs: validate
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    permissions:
      contents: read
      packages: write
    uses: silvester-io-workflows/workflow-product-development-spec/.github/workflows/publish.yaml@v1
    with:
      revision: ${{ github.sha }}
      publish: true
```

Validation-only calls have no package-write permission. Publishing validates the exact revision again and requires it to be on first-parent main history. For a same-workflow token-driven merge, call this workflow after that merge with the successful merge response's exact commit SHA. A push caused by GITHUB_TOKEN does not start another push workflow. Never publish PR head commits. Prefer a pinned reusable workflow commit in privileged callers.

## Product Definition authoring contract

- `project/vision.yaml` contains one `vision.description`.
- Resource YAML documents contain `resources`, each with a unique `id`, a `kind`, and a mapping `spec`. The resource kind and specification contents are opaque to the workflow.
- Decision YAML documents contain `decisions`, each with a unique `id`, `title`, and `rationale`.
- Requirements are individual `project/requirements/<domain>/<ID>-<slug>/requirement.yaml` documents, optionally nested under one or more sub-feature directories (lowercase snake_case, optionally prefixed with a two-digit number, e.g. `01_assistant`) between the domain and the requirement directory. Their `id` must match the directory and be unique; optional `resource` and `origin` must refer to declared resource and decision IDs. `enabled` is an optional boolean (default true). `title`, `description`, and `assurances` are optional.
- Each assurance has a name and optional JSON-compatible parameters. The workflow does not enumerate assurance names, interpret resource kind schemas, or validate assurance-specific parameter semantics. Those belong to consumers.
- A `behavior.gherkin` assurance identifies its suite via a unique lowercase 12-hex `suiteId` and a lowercase kebab-case `feature` filename beside its requirement. Every canonical feature is referenced exactly once and parses and compiles to executable Gherkin scenarios. Canonical and checkpoint-normalized executable scenarios are checked for matching identity and steps.
- A `behavior.ruleset` assurance has `parameters.rulesetId` (unique lowercase 12-hex identity), a nonempty mapping of lowercase kebab-case rule identifiers to nonempty normative statements, and a nonempty `suites` sequence of ordinary Gherkin parameter objects. Each nested suite uses the same canonical filename and globally unique suite ID contract. Each compiled scenario carries at least one `@rule-<id>` tag referencing a rule in that ruleset; every rule must be referenced. This is structural traceability, not semantic coverage verification. The existing manifest retains its flat suite inventory; the canonical requirement YAML preserves ownership and rules. Existing standalone Gherkin assurances are unchanged.
- YAML uses unique string mapping keys and JSON-compatible values. Files must be regular tracked Git files; symlinks, submodules, unsafe paths and oversized inputs are rejected.

Consumers must adhere to this contract. A structurally valid, correctly published package that a consumer cannot interpret is a consumer compatibility/validation failure, not a reason to require consumer tooling in the publication pipeline. An actual defect in generic validation or packaging belongs here.

## Package contract (formatVersion 1)

- ID: `Ao.<owner>.<repository>.ProductDefinition`.
- Stable version: `1.0.<first-parent commit count>` (main must not be rewritten). This orders versions by source history, even if an older CI run finishes late. A retry of the same commit uses the same version and verifies the registry payload after publishing or a version conflict.
- `project/`: every regular tracked file, read from Git blobs without newline conversion.
- `specifications/manifest.json`: package ID/version, full source repository and commit, SHA-256 for each payload file, and suite objects with ID, canonical path, SHA-256 and executable SHA-256.
- `specifications/<suiteId>.feature`: exact executable feature. Checkpoint annotations are stripped only from step suffixes, with replay tags added to affected scenarios. If transformed, the original is also present at `specifications/<suiteId>.canonical.feature`; the original is always present in `project/`.
- No assemblies, dependencies, MSBuild targets or executable build assets.

Consumers must verify metadata, hashes and suite declarations, and pin the resolved version for an evaluation. The package's GitHub registry must grant read access to consuming implementation repository workflows and AO's existing read credential. Use an exact-version package reference with GeneratePathProperty and link the appropriate feature.

Run packaging regression tests with `python -m pip install PyYAML==6.0.3 gherkin-official==43.1.2` and `python test_workflow.py -v`.
