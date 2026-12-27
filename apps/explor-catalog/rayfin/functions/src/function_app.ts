import {
  AudienceType,
  UserDataFunctions,
  type RayfinContext,
} from "@microsoft/fabric-user-data-functions";

type AppSchema = Record<never, never>;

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

udf.func(
  "getCatalogSnapshot",
  async (ctx: RayfinContext<AppSchema, AudienceType.Storage>): Promise<CatalogSnapshot> => {
    // TODO: Fetch from SQL table once connector is configured
    // For now, return sample data to verify deployment works
    return {
      source: {
        provider: "github",
        repository: "fabric-demo",
        branch: "main",
        revision: "unknown",
      },
      generatedAt: new Date().toISOString(),
      products: [
        {
          id: "sales_orders",
          name: "Sales Orders",
          owner: "Sales Team",
          description: "Sales order transactions",
        },
        {
          id: "customers",
          name: "Customers",
          owner: "CRM Team",
          description: "Customer master data",
        },
      ],
    };
  },
  [],
);

export default udf;