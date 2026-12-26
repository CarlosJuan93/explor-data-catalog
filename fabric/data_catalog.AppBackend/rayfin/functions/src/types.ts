export type CatalogSnapshot = {
  source: {
    provider: string;
    repository: string;
    branch: string;
    revision: string;
  };
  generatedAt: string;
  products: unknown[];
};

export type AppFunctionsSchema = {
  getCatalogSnapshot: {
    input: Record<string, never>;
    output: CatalogSnapshot;
  };
};
