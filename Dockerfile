FROM python:3.12-slim-bookworm
ARG REVISION=local
LABEL org.opencontainers.image.revision=$REVISION
WORKDIR /lab
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/lab
COPY requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock && python -m pip check
COPY LICENSE THIRD_PARTY_NOTICES.md ./
COPY code/ ./
COPY tests/ ./tests/
RUN touch tests/__init__.py && python -B -m unittest discover && python -B -c "import inventory,worker,online,native; import os; os.environ['LAB_ORIGIN']='http://localhost'; import fullserver"
USER 1000:1000
ENTRYPOINT ["python","-B","bootstrap.py"]
CMD ["web"]

