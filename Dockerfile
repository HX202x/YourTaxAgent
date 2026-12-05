FROM node:22-bookworm-slim AS frontend
WORKDIR /app
COPY package.json vite.config.js ./
RUN npm install --include=dev --no-audit --no-fund
COPY frontend ./frontend
RUN npm run build

FROM golang:1.23-bookworm AS exporter
WORKDIR /src
COPY services/exporter/ ./
RUN CGO_ENABLED=0 go build -trimpath -o /go-exporter .

FROM maven:3.9-eclipse-temurin-21 AS validator
WORKDIR /src
COPY services/validator/ ./
RUN mvn -B package
RUN mkdir -p /kosit/config \
    && curl -fsSL --retry 5 --retry-delay 5 https://repo.maven.apache.org/maven2/org/kosit/validator/1.6.3/validator-1.6.3-standalone.jar -o /kosit/validator.jar \
    && curl -fsSL --retry 5 --retry-delay 5 https://github.com/itplr-kosit/validator-configuration-xrechnung/releases/download/v2026-08-31/xrechnung-3.0.2-validator-configuration-2026-08-31.zip -o /tmp/kosit.zip \
    && cd /kosit/config && jar xf /tmp/kosit.zip

FROM eclipse-temurin:21-jre-jammy AS jre
FROM python:3.13-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
ENV JAVA_HOME=/opt/java/openjdk \
    GO_EXPORT_BINARY=/opt/go-exporter \
    BATCH_EXPORT_ENABLED=1 \
    VALIDATOR_COMMAND=/opt/validate-invoice \
    KOSIT_JAR=/opt/kosit/validator.jar \
    KOSIT_CONFIG=/opt/kosit/config
ENV PATH="/opt/java/openjdk/bin:${PATH}"
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY manage.py .
COPY taxapp ./taxapp
COPY scripts/start_render.py ./start_render.py
COPY scripts/build_demo_validation.py ./build_demo_validation.py
COPY scripts/validate_invoice.sh /opt/validate-invoice
COPY --from=exporter /go-exporter /opt/go-exporter
COPY --from=validator /src/target/invoice-validator-0.1.0.jar /opt/validator/invoice-validator.jar
COPY --from=validator /kosit /opt/kosit
COPY --from=jre /opt/java/openjdk /opt/java/openjdk
COPY --from=frontend /app/web ./web
RUN sed -i 's/\r$//' /opt/validate-invoice && chmod 755 /opt/validate-invoice && python manage.py collectstatic --noinput
RUN python build_demo_validation.py
CMD ["python", "start_render.py"]
