package org.yourtaxhelper.validator

import jakarta.servlet.http.HttpServletRequest
import java.nio.file.Path
import java.security.MessageDigest
import java.util.concurrent.Semaphore
import org.springframework.boot.autoconfigure.SpringBootApplication
import org.springframework.boot.runApplication
import org.springframework.http.HttpStatus
import org.springframework.web.bind.annotation.PostMapping
import org.springframework.web.bind.annotation.RestController
import org.springframework.web.server.ResponseStatusException

@SpringBootApplication(proxyBeanMethods = false)
class ValidatorApplication

fun main(args: Array<String>) {
    runApplication<ValidatorApplication>(*args)
}

@RestController
class InvoiceValidationController {
    private val validator = KositValidator()
    private val slot = Semaphore(1)
    private val secret = required("VALIDATOR_TOKEN").toByteArray()
    private val jar = Path.of(required("KOSIT_JAR"))
    private val config = Path.of(required("KOSIT_CONFIG"))
    private val maxBytes = 5 * 1024 * 1024

    @PostMapping("/validate", consumes = ["application/xml"])
    fun validate(request: HttpServletRequest): KositValidator.Result {
        val supplied = request.getHeader("Authorization").orEmpty().toByteArray()
        if (!MessageDigest.isEqual("Bearer ".toByteArray() + secret, supplied)) {
            throw ResponseStatusException(HttpStatus.UNAUTHORIZED)
        }
        if (!slot.tryAcquire()) {
            throw ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Validator busy")
        }
        try {
            val xml = request.inputStream.readNBytes(maxBytes + 1)
            if (xml.size > maxBytes) {
                throw ResponseStatusException(HttpStatus.PAYLOAD_TOO_LARGE)
            }
            return try {
                validator.validate(xml, jar, config)
            } catch (failure: InterruptedException) {
                Thread.currentThread().interrupt()
                throw ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Validation interrupted", failure)
            } catch (failure: Exception) {
                throw ResponseStatusException(HttpStatus.SERVICE_UNAVAILABLE, "Validation unavailable", failure)
            }
        } finally {
            slot.release()
        }
    }

    private fun required(key: String) = requireNotNull(System.getenv(key)?.takeIf { it.isNotBlank() }) {
        "Missing environment variable $key"
    }
}
