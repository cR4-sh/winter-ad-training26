FROM postgres:16
COPY entrypoint.sh cleaner.sh /usr/local/bin/
COPY init/ /docker-entrypoint-initdb.d/
COPY *.conf clean.sql /etc/pgcommons/
ENTRYPOINT ["entrypoint.sh"]
CMD ["postgres"]
