#!/bin/sh
set -eu
exec java -Xmx48m -XX:+UseSerialGC \
    -Dloader.main=org.yourtaxhelper.validator.ValidatorCliKt \
    -cp /opt/validator/invoice-validator.jar org.springframework.boot.loader.launch.PropertiesLauncher
