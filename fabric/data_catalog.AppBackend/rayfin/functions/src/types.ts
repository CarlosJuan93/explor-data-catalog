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

export type RefreshJob = {
  jobInstanceId: string;
  retryAfterSeconds: number;
};

export type RefreshStatus = {
  jobInstanceId: string;
  status: string;
  message?: string;
};

export type AppFunctionsSchema = {
  getCatalogSnapshot: {
    input: Record<string, never>;
    output: CatalogSnapshot;
  };
  startCatalogRefresh: {
    input: Record<string, never>;
    output: RefreshJob;
  };
  getCatalogRefreshStatus: {
    input: { jobInstanceId: string };
    output: RefreshStatus;
  };
};
