# HR Onboarding Document Pipeline

Automated document generation system for employee onboarding. Takes structured employee data as input, determines which forms are required based on employment type and company policy, fills each document using coordinate-based field mappings, and produces a complete onboarding packet as a single merged PDF or zip archive.

## How It Works

1. **Input Validation** — Employee data (JSON) is validated against a strict Pydantic schema covering identity, address, employment details, tax information, emergency contacts, and banking.

2. **Rules Engine** — A config-driven rules engine (`rules_config.json`) evaluates which documents are required. Rules are keyed by employment type and support conditional logic (field presence, salary thresholds, department matching). Adding a new document type means adding one entry to the config file and its field mapping — no code changes.

3. **PDF Generation** — Each required document is filled using coordinate-based field mappings (JSON files in `mappings/`). When a blank PDF template exists in `templates/`, data is overlaid onto the template. Otherwise, a standalone form is generated with the correct field layout.

4. **Packaging** — All filled documents are merged into a single PDF packet or bundled as a zip archive of individual files. A plain-text manifest is written alongside the output listing every included document and why it was required.

### Document Matrix

| Employment Type | Documents Generated |
|----------------|-------------------|
| Full-Time | W-4, I-9, NDA, Benefits Enrollment, Direct Deposit*, Emergency Contact |
| Part-Time | W-4, I-9, NDA, Direct Deposit*, Emergency Contact |
| Contractor | W-9, NDA, Contractor Agreement |
| Intern | I-9, NDA, Intern Agreement, Emergency Contact |

\* Direct Deposit is included only when banking information is provided.

## Installation

```bash
cd hr-onboarding-pipeline
pip install -r requirements.txt
```

Requires Python 3.10+.

## Usage

### Generate a full-time employee packet

```bash
python main.py employees/full_time.json
```

### Generate a contractor packet with zip output

```bash
python main.py employees/contractor.json --zip
```

### Specify output directory

```bash
python main.py employees/intern.json --output-dir ./packets
```

### Use a custom rules configuration

```bash
python main.py employees/full_time.json --rules custom_rules.json
```

### Enable debug logging

```bash
python main.py employees/full_time.json -v
```

## Project Structure

```
.
├── main.py                    # CLI entry point
├── schema.py                  # Pydantic data models
├── rules.py                   # Config-driven rules engine
├── rules_config.json          # Document requirement rules
├── pdf_filler.py              # Coordinate-based PDF generation
├── generator.py               # Pipeline orchestrator
├── mappings/                  # Field mapping configs (one per document type)
│   ├── w4.json
│   ├── w9.json
│   ├── i9.json
│   ├── nda.json
│   ├── benefits_enrollment.json
│   ├── direct_deposit.json
│   ├── contractor_agreement.json
│   ├── intern_agreement.json
│   └── emergency_contact.json
├── templates/                 # Blank PDF templates (optional, overlay mode)
├── employees/                 # Input data files
│   ├── full_time.json
│   ├── contractor.json
│   └── intern.json
└── output/                    # Generated packets (gitignored)
```

## Adding a New Document Type

1. Create a field mapping file in `mappings/` (see existing files for the schema).
2. Add a rule entry in `rules_config.json` specifying which employment types require it and any conditions.
3. Optionally place a blank PDF template in `templates/` for overlay mode.

No Python code changes are needed.

## Field Mapping Format

Each mapping file defines where employee data fields are rendered on the page:

```json
{
  "document_type": "w4",
  "display_name": "IRS Form W-4",
  "page_size": [612, 792],
  "fields": [
    {
      "field_name": "full_name",
      "label": "Employee Name",
      "x": 50,
      "y": 660,
      "font_size": 11,
      "font": "Helvetica",
      "max_width": 300
    }
  ]
}
```

- `field_name` supports dot notation for nested data (e.g., `address.street`, `emergency_contact.phone`).
- `page_size` is in points (612x792 = US Letter).
- Coordinates use PDF convention: origin at bottom-left, y increases upward.

## Rules Configuration

Rules in `rules_config.json` support:

- **`applies_to`** — List of employment types, or `["all"]` for universal rules.
- **`condition`** — Optional logic: `field_equals`, `field_not_null`, `salary_above`, or `always`.
- **`priority`** — Controls document ordering in the packet (lower values appear first).
