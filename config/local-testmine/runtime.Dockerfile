FROM intermine-local-testmine-build:java21
COPY input/tomcat-9.0.124.zip /tmp/tomcat.zip
RUN python3 -m zipfile -e /tmp/tomcat.zip /opt \
    && rm /tmp/tomcat.zip \
    && rm -rf /opt/apache-tomcat-9.0.124/webapps/* \
    && sed -i 's/port="8080"/port="8096"/' /opt/apache-tomcat-9.0.124/conf/server.xml \
    && chown -R 1000:1000 /opt/apache-tomcat-9.0.124
COPY --chown=1000:1000 deploy/yeastmine /opt/apache-tomcat-9.0.124/webapps/yeastmine
USER 1000:1000
WORKDIR /opt/apache-tomcat-9.0.124
ENV CATALINA_HOME=/opt/apache-tomcat-9.0.124
EXPOSE 8096
CMD ["java", "-Xms256m", "-Xmx2g", "-DSKIP_IDENTIFIER_CHECK=true", "-Dcatalina.home=/opt/apache-tomcat-9.0.124", "-Dcatalina.base=/opt/apache-tomcat-9.0.124", "-Djava.io.tmpdir=/tmp", "--add-opens=java.base/java.lang=ALL-UNNAMED", "--add-opens=java.base/java.io=ALL-UNNAMED", "--add-opens=java.base/java.util=ALL-UNNAMED", "-cp", "bin/bootstrap.jar:bin/tomcat-juli.jar", "org.apache.catalina.startup.Bootstrap", "start"]
