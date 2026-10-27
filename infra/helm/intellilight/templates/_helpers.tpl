{{/* Common labels of every object of the chart. */}}
{{- define "intellilight.labels" -}}
app.kubernetes.io/part-of: intellilight
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end }}

{{/* Full image reference: intellilight.image (list $ "simWorker") */}}
{{- define "intellilight.image" -}}
{{- $root := index . 0 -}}
{{- $name := index $root.Values.images (index . 1) -}}
{{- /* toString: helm --set reads an all-digit commit such as 8344753 as a number */ -}}
{{- printf "%s%s:%s" $root.Values.images.registry $name (toString (required "images.tag is required" $root.Values.images.tag)) -}}
{{- end }}

{{/* Lake access of every step: the fsspec URL, the S3-compatible endpoint shared by s3fs and
Spark (FSSPEC_S3_ENDPOINT_URL), and keys from a Secret on kind only (invariant 10). */}}
{{- define "intellilight.lakeEnv" -}}
- name: INTELLILIGHT_LAKE_URL
  value: {{ required "lake.url is required" .Values.lake.url | quote }}
- name: AWS_DEFAULT_REGION
  value: {{ .Values.lake.region | quote }}
{{- with .Values.lake.s3Endpoint }}
- name: FSSPEC_S3_ENDPOINT_URL
  value: {{ . | quote }}
{{- end }}
{{- with .Values.lake.credentialsSecret }}
- name: AWS_ACCESS_KEY_ID
  valueFrom: {secretKeyRef: {name: {{ . }}, key: AWS_ACCESS_KEY_ID}}
- name: AWS_SECRET_ACCESS_KEY
  valueFrom: {secretKeyRef: {name: {{ . }}, key: AWS_SECRET_ACCESS_KEY}}
{{- end }}
{{- end }}

{{/* The Postgres registry for the trainer and promote steps (libpq variables, D-042). */}}
{{- define "intellilight.pgEnv" -}}
- name: PGHOST
  value: postgres.{{ .Values.namespaces.platform }}.svc.cluster.local
- name: PGPORT
  value: "5432"
- name: PGDATABASE
  value: {{ .Values.postgres.database | quote }}
- name: PGUSER
  value: {{ .Values.postgres.user | quote }}
- name: PGPASSWORD
  valueFrom: {secretKeyRef: {name: {{ .Values.postgres.passwordSecret }}, key: password}}
{{- end }}

{{/* Kafka of the streaming monitor (D-033): the plain listener of the Strimzi cluster. */}}
{{- define "intellilight.kafkaEnv" -}}
- name: KAFKA_BOOTSTRAP
  value: {{ .Values.streaming.kafka.name }}-kafka-bootstrap.{{ .Values.namespaces.platform }}.svc.cluster.local:9092
{{- end }}
