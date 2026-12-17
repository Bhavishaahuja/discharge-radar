# Rebuild everything from scratch. Synthea needs Java 17+; it takes ~40 min and ~11 GB of disk.
SYNTHEA_JAR = tools/synthea.jar
SYNTHEA = java -Xmx10g -jar $(SYNTHEA_JAR) --exporter.csv.export=true --exporter.fhir.export=false \
  --exporter.hospital.fhir.export=false --exporter.practitioner.fhir.export=false \
  --exporter.years_of_history=10 --exporter.csv.folder_per_run=false

.PHONY: all data warehouse model dashboard docs test eval eval-selftest

all: warehouse model dashboard docs test eval-selftest

$(SYNTHEA_JAR):
	mkdir -p tools && curl -sSL -o $@ https://github.com/synthetichealth/synthea/releases/download/master-branch-latest/synthea-with-dependencies.jar

data: $(SYNTHEA_JAR)
	$(SYNTHEA) -s 42 -cs 42 -p 6000 --exporter.baseDirectory=./data/raw/synthea Illinois
	$(SYNTHEA) -s 7 -cs 7 -p 10000 -a 45-95 --exporter.baseDirectory=./data/raw/synthea_adults \
	  "--exporter.csv.excluded_files=claims.csv,claims_transactions.csv,imaging_studies.csv,immunizations.csv,medications.csv,supplies.csv,devices.csv,allergies.csv,careplans.csv" Illinois
	python etl/fetch_cms.py

warehouse:
	python etl/load.py

model:
	python model/train_risk_model.py

dashboard:
	python dashboard/export_extracts.py && python dashboard/render_preview.py

docs:
	python docs/build_data_dictionary.py

test:
	python -m pytest -q assistant/tests

eval-selftest:
	python -m assistant.eval.run_eval --self-test

eval:  # calls Claude: needs `ant auth login` or ANTHROPIC_API_KEY
	python -m assistant.eval.run_eval
