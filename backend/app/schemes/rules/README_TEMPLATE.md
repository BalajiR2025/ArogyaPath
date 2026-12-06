# Scheme Eligibility Rule Template (YAML)
# Replace "TO VERIFY" values strictly from verified official scheme documents.
# Never invent eligibility criteria, income limits, or citations.

id: scheme_template_id
name: "Scheme Name (English)"
name_ta: "திட்டத்தின் பெயர் (Tamil — review: needed)"
level: state # state or central
criteria:
  mode: all # all or any
  conditions:
    - field: state
      op: eq # eq | in | not_in | lte | gte | is_true | is_false | contains_any | to_verify
      value: TO VERIFY
    - field: ration_card_type
      op: in
      value:
        - TO VERIFY
    - field: income_band
      op: to_verify
      value: TO VERIFY
documents_required:
  - TO VERIFY
how_to_apply: TO VERIFY
source_url: TO VERIFY
last_verified: TO VERIFY
status: draft
reviewed_by: null
