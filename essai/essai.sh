#!/usr/bin/env bash
# Essai de bout en bout, isole de la vraie pile. Mode d'emploi : essai/LISEZMOI.md
set -euo pipefail
cd "$(dirname "$0")/.."

SOURCE_DES_MODELES="${SOURCE_DES_MODELES:-rag-ingestion-pipeline_docling_models}"

dc() {
    TORCH_VARIANT=cpu docker compose -p essai-rag --env-file essai/.env \
        -f docker-compose.yml -f essai/compose.essai.yml "$@"
}

creer_les_reglages() {
    [ -f essai/.env ] && return
    # Des cles tirees au hasard, qui ne servent qu'a cette pile.
    sed -E '/^(SEAWEEDFS_R[WO]_(ACCESS|SECRET)_KEY|DAGSTER_POSTGRES_PASSWORD|AGENT_SERVICE_URL)=/d' \
        .env.example > essai/.env
    for nom in SEAWEEDFS_RW_ACCESS_KEY SEAWEEDFS_RW_SECRET_KEY SEAWEEDFS_RO_ACCESS_KEY \
        SEAWEEDFS_RO_SECRET_KEY DAGSTER_POSTGRES_PASSWORD; do
        echo "$nom=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')" >> essai/.env
    done
    echo "AGENT_SERVICE_URL=" >> essai/.env
    chmod 600 essai/.env
}

copier_les_modeles() {
    # Le volume d'origine est monte en lecture seule. Absent, il n'est pas cree.
    docker volume inspect "$SOURCE_DES_MODELES" > /dev/null
    docker run --rm --network none -v "$SOURCE_DES_MODELES":/origine:ro \
        -v essai-rag-modeles:/copie busybox sh -c \
        '[ -d /copie/huggingface ] || cp -a /origine/huggingface /copie/; chown -R 1000:1000 /copie'
}

outil() {
    dc run --rm --no-deps -T -e PYTHONPATH=/app -w /app docling-service python -m "$@"
}

case "${1:-}" in
    monter)
        creer_les_reglages
        uv run --frozen python essai/creer_les_documents.py > /dev/null
        dc build
        dc create docling-service
        copier_les_modeles
        dc up -d --wait chromadb metad storaged graphd seaweedfs postgres-dagster docling-service
        dc up -d
        echo "Dagster : http://127.0.0.1:13002 (l'ingestion part seule en une minute)"
        ;;
    reingerer)
        etiquette="essai-$(date +%s)"
        for capteur in pdfs_sensor livres_html_sensor markdown_sensor; do
            dc exec -T -w /opt/dagster/app -e PYTHONPATH=/opt/dagster/app dagster-webserver \
                dagster sensor cursor "$capteur" --set "reingerer:$etiquette" -w src/workspace.yaml
        done
        ;;
    controler)
        outil src.verify_data
        outil src.verify_contract
        ;;
    mesurer)
        dc run --rm --no-deps -T -e PYTHONPATH=/app -w /app -v "$PWD/essai:/essai:ro" \
            docling-service python /essai/mesurer_recuperation.py
        ;;
    outil) shift; outil "$@" ;;
    dc) shift; dc "$@" ;;
    demonter) dc --profile studio down -v ;;
    *)
        echo "usage : essai/essai.sh monter | controler | reingerer | mesurer | outil <module> | dc ... | demonter"
        exit 2
        ;;
esac
