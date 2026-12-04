package org.yourtaxhelper.validator

import com.fasterxml.jackson.databind.ObjectMapper
import java.nio.file.Path

fun main() {
    val xml = System.`in`.readNBytes(5 * 1024 * 1024 + 1)
    require(xml.size <= 5 * 1024 * 1024) { "Invoice exceeds the validation limit" }
    val result = KositValidator().validate(
        xml, Path.of(System.getenv("KOSIT_JAR")), Path.of(System.getenv("KOSIT_CONFIG")), 145,
    )
    ObjectMapper().writeValue(System.out, result)
}
