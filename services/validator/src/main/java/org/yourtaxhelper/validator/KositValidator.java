package org.yourtaxhelper.validator;

import java.io.IOException;
import java.io.ByteArrayInputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.List;
import java.util.concurrent.TimeUnit;
import javax.xml.XMLConstants;
import javax.xml.parsers.DocumentBuilderFactory;
import javax.xml.parsers.ParserConfigurationException;
import org.w3c.dom.Element;
import org.xml.sax.SAXException;

public final class KositValidator {
    private static final String REPORT = "http://www.xoev.de/de/validator/varl/1";

    public record Finding(String code, String message, String location) {}
    public record Result(boolean accepted, List<Finding> findings) {}

    public Result validate(byte[] xml, Path jar, Path config)
            throws IOException, InterruptedException, ParserConfigurationException, SAXException {
        return validate(xml, jar, config, 45);
    }

    public Result validate(byte[] xml, Path jar, Path config, int timeoutSeconds)
            throws IOException, InterruptedException, ParserConfigurationException, SAXException {
        secureFactory().newDocumentBuilder().parse(new ByteArrayInputStream(xml));
        Path work = Files.createTempDirectory("kosit-");
        try {
            Files.write(work.resolve("invoice.xml"), xml);
            Process process = new ProcessBuilder("java", "-Xmx192m", "-XX:+UseSerialGC", "-jar", jar.toAbsolutePath().toString(),
                    "-s", config.resolve("scenarios.xml").toAbsolutePath().toString(),
                    "-r", config.toAbsolutePath().toString(), "invoice.xml")
                    .directory(work.toFile())
                    .redirectOutput(ProcessBuilder.Redirect.DISCARD)
                    .redirectError(ProcessBuilder.Redirect.DISCARD)
                    .start();
            try {
                if (!process.waitFor(timeoutSeconds, TimeUnit.SECONDS)) {
                    throw new IOException("KoSIT validation timed out");
                }
            } finally {
                if (process.isAlive()) {
                    process.destroyForcibly();
                    process.waitFor();
                }
            }
            return readReport(work.resolve("invoice-report.xml"));
        } finally {
            try (var paths = Files.walk(work)) {
                for (Path path : paths.sorted(Comparator.reverseOrder()).toList()) {
                    Files.deleteIfExists(path);
                }
            }
        }
    }

    private DocumentBuilderFactory secureFactory() throws ParserConfigurationException {
        var factory = DocumentBuilderFactory.newInstance();
        factory.setNamespaceAware(true);
        factory.setFeature(XMLConstants.FEATURE_SECURE_PROCESSING, true);
        factory.setFeature("http://apache.org/xml/features/disallow-doctype-decl", true);
        factory.setAttribute(XMLConstants.ACCESS_EXTERNAL_DTD, "");
        factory.setAttribute(XMLConstants.ACCESS_EXTERNAL_SCHEMA, "");
        return factory;
    }

    private Result readReport(Path path) throws IOException, ParserConfigurationException, SAXException {
        Element root = secureFactory().newDocumentBuilder().parse(path.toFile()).getDocumentElement();
        var assessments = root.getElementsByTagNameNS(REPORT, "assessment");
        if (assessments.getLength() != 1) {
            throw new IOException("Missing KoSIT assessment");
        }
        Element assessment = (Element) assessments.item(0);
        boolean accepted = assessment.getElementsByTagNameNS(REPORT, "accept").getLength() == 1;
        boolean rejected = assessment.getElementsByTagNameNS(REPORT, "reject").getLength() == 1;
        if (accepted == rejected) {
            throw new IOException("Invalid KoSIT assessment");
        }
        var findings = new ArrayList<Finding>();
        var messages = root.getElementsByTagNameNS(REPORT, "message");
        for (int i = 0; i < Math.min(messages.getLength(), 50); i++) {
            Element message = (Element) messages.item(i);
            findings.add(new Finding(message.getAttribute("code"), message.getTextContent().strip(),
                    message.getAttribute("location")));
        }
        return new Result(accepted, findings);
    }
}
