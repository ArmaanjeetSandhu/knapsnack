import Papa from "papaparse";

import { processCSVData } from "../lib/csvParser";

import type { FoodItem } from "../services/api";

type RawCsvRow = Record<string, string | undefined>;

export interface CsvParseConfig {
  header: boolean;
  dynamicTyping: (field: string | number) => boolean;
  skipEmptyLines: boolean;
  complete: (results: Papa.ParseResult<RawCsvRow>) => void;
  error: (error: Error) => void;
}

interface UseCsvImportReturn {
  handleFileDrop: (file: File | null | undefined) => void;
  createParseConfig: (errorPrefix: string) => CsvParseConfig;
}

export const useCsvImport = (
  onImportSuccess: (foods: FoodItem[]) => void,
  onImportError?: (error: string) => void,
): UseCsvImportReturn => {
  const handleParseComplete = (results: Papa.ParseResult<RawCsvRow>): void => {
    const result = processCSVData(results);
    if (result.success) onImportSuccess(result.data);
    else onImportError?.(result.error);
  };

  const createParseConfig = (errorPrefix: string): CsvParseConfig => ({
    header: true,
    dynamicTyping: (field: string | number) => field !== "Food Item",
    skipEmptyLines: true,
    complete: handleParseComplete,
    error: (error: Error) => {
      onImportError?.(`${errorPrefix}: ${error.message}`);
    },
  });

  const handleFileDrop = (file: File | null | undefined): void => {
    if (!file) return;
    if (file.type === "text/csv" || file.name.endsWith(".csv"))
      Papa.parse<RawCsvRow>(file, createParseConfig("Error reading file"));
    else onImportError?.("Please drop a valid CSV file.");
  };

  return { handleFileDrop, createParseConfig };
};
