.PHONY: dev demo test eval models index

dev:
	docker compose up --build

demo:
	cd backend && python scripts/seed_demo.py --ephemeral-passwords

test:
	cd backend && pytest
	cd frontend && npm run lint && npm run build

eval:
	python -m evaluation.run_eval

models:
	cd backend && python scripts/fetch_models.py

index:
	cd backend && python -m app.schemes.indexer
