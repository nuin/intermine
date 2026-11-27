FROM postgres:15.17-bookworm
COPY --chmod=0644 init-database.sh /docker-entrypoint-initdb.d/10-testmine.sh
