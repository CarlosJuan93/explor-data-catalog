import {
  AudienceType,
  UserDataFunctions,
  type RayfinContext,
} from "@microsoft/fabric-user-data-functions";

type AppSchema = Record<string, never>;

type CatalogSnapshot = {
  source: {
    provider: string;
    repository: string;
    branch: string;
    revision: string;
  };
  generatedAt: string;
  products: unknown[];
};

type RefreshJob = {
  jobInstanceId: string;
  retryAfterSeconds: number;
};

type RefreshStatus = {
  jobInstanceId: string;
  status: string;
  message?: string;
};

const udf = new UserDataFunctions();
const fabricApi = "https://api.fabric.microsoft.com/v1";
const uuidPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function validateSnapshot(value: unknown): asserts value is CatalogSnapshot {
  if (
    !isRecord(value) ||
    !isRecord(value.source) ||
    typeof value.source.provider !== "string" ||
    typeof value.source.repository !== "string" ||
    typeof value.source.branch !== "string" ||
    typeof value.source.revision !== "string" ||
    typeof value.generatedAt !== "string" ||
    !Array.isArray(value.products)
  ) {
    throw new Error("The OneLake catalog snapshot has an invalid format.");
  }
}

async function fabricRequest(
  url: string,
  token: string,
  init: RequestInit = {},
): Promise<Response> {
  const response = await fetch(url, {
    ...init,
    headers: {
      Authorization: `Bearer ${token}`,
      ...init.headers,
    },
  });
  if (!response.ok) {
    throw new Error(`Fabric request failed with HTTP ${response.status}.`);
  }
  return response;
}

function requireWorkspaceId(ctx: RayfinContext<AppSchema, AudienceType.Fabric>): string {
  const workspaceId = ctx.Secrets.CATALOG_WORKSPACE_ID;
  if (!uuidPattern.test(workspaceId)) {
    throw new Error("CATALOG_WORKSPACE_ID must be a Fabric workspace UUID.");
  }
  return workspaceId;
}

function requireNotebookId(ctx: RayfinContext<AppSchema, AudienceType.Fabric>): string {
  const notebookId = ctx.Secrets.CATALOG_NOTEBOOK_ID;
  if (!uuidPattern.test(notebookId)) {
    throw new Error("CATALOG_NOTEBOOK_ID must be a Fabric notebook UUID.");
  }
  return notebookId;
}

udf.func(
  "getCatalogSnapshot",
  async (ctx: RayfinContext<AppSchema, AudienceType.Storage>): Promise<CatalogSnapshot> => {
    const fileUrl = ctx.Secrets.CATALOG_FILE_URL;
    if (!fileUrl.startsWith("https://onelake.dfs.fabric.microsoft.com/")) {
      throw new Error("CATALOG_FILE_URL must be an HTTPS OneLake DFS file URL.");
    }
    const response = await fabricRequest(fileUrl, ctx.Tokens.Storage);
    const snapshot: unknown = await response.json();
    validateSnapshot(snapshot);
    return snapshot;
  },
  [],
);

udf.func(
  "startCatalogRefresh",
  async (ctx: RayfinContext<AppSchema, AudienceType.Fabric>): Promise<RefreshJob> => {
    const workspaceId = requireWorkspaceId(ctx);
    const notebookId = requireNotebookId(ctx);
    const url =
      `${fabricApi}/workspaces/${workspaceId}/items/${notebookId}` +
      "/jobs/RunNotebook/instances";
    const response = await fabricRequest(url, ctx.Tokens.Fabric, { method: "POST" });
    const location = response.headers.get("Location");
    if (!location) {
      throw new Error("Fabric accepted the refresh but did not return a job location.");
    }
    const jobUrl = new URL(location, fabricApi);
    const match = jobUrl.pathname.match(/\/jobs\/instances\/([^/]+)$/);
    if (jobUrl.origin !== fabricApi || !match || !uuidPattern.test(match[1])) {
      throw new Error("Fabric returned an invalid notebook job location.");
    }
    const retryAfter = Number(response.headers.get("Retry-After"));
    return {
      jobInstanceId: match[1],
      retryAfterSeconds: Number.isFinite(retryAfter) && retryAfter > 0 ? retryAfter : 10,
    };
  },
  [],
);

udf.func(
  "getCatalogRefreshStatus",
  async (
    ctx: RayfinContext<AppSchema, AudienceType.Fabric>,
    jobInstanceId: string,
  ): Promise<RefreshStatus> => {
    const workspaceId = requireWorkspaceId(ctx);
    const notebookId = requireNotebookId(ctx);
    if (!uuidPattern.test(jobInstanceId)) {
      throw new Error("jobInstanceId must be a UUID.");
    }
    const url =
      `${fabricApi}/workspaces/${workspaceId}/items/${notebookId}` +
      `/jobs/instances/${jobInstanceId}`;
    const response = await fabricRequest(url, ctx.Tokens.Fabric);
    const job: unknown = await response.json();
    if (!isRecord(job) || typeof job.status !== "string") {
      throw new Error("Fabric returned an invalid notebook job status.");
    }
    const status: RefreshStatus = {
      jobInstanceId,
      status: job.status,
    };
    if (job.status === "Failed") {
      status.message = "The notebook failed. Review its run history in Fabric.";
    }
    return status;
  },
  [],
);
