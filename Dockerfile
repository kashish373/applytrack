FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY applytrack applytrack
COPY static static
RUN useradd app && mkdir /data && chown app /data
USER app
ENV APPLYTRACK_DB=/data/applytrack.db
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "--factory", "applytrack.api:create_app", "--host", "0.0.0.0", "--port", "8000"]
