package main

import (
	"encoding/csv"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"strings"
)

func safeCell(value string) string {
	trimmed := strings.TrimSpace(value)
	if (trimmed != "" && strings.ContainsRune("=+-@", rune(trimmed[0]))) ||
		strings.HasPrefix(value, "\t") || strings.HasPrefix(value, "\r") || strings.HasPrefix(value, "\n") {
		return "'" + value
	}
	return value
}

func export(input io.Reader, output io.Writer) error {
	var rows [][5]string
	if err := json.NewDecoder(input).Decode(&rows); err != nil {
		return err
	}
	if _, err := io.WriteString(output, "\ufeff"); err != nil {
		return err
	}
	writer := csv.NewWriter(output)
	writer.Comma = ';'
	if err := writer.Write([]string{"Rechnungsnummer", "Lieferant", "Betrag", "Währung", "Kategorie"}); err != nil {
		return err
	}
	for _, row := range rows {
		for i, value := range row {
			row[i] = safeCell(value)
		}
		if err := writer.Write(row[:]); err != nil {
			return err
		}
	}
	writer.Flush()
	return writer.Error()
}

func main() {
	if err := export(os.Stdin, os.Stdout); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(1)
	}
}
