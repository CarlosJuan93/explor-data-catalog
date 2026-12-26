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

const udf = new UserDataFunctions();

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
