ARG BASE
FROM ${BASE}
COPY candidate.py /app/candidate.py
CMD ["python", "-m", "uvicorn", "candidate:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--workers", "1"]
