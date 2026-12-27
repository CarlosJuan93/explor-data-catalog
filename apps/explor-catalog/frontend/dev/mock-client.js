// Mock of services/rayfin-client.js for `npm run dev:mock`: the UI runs without Fabric or sign-in.
import sample from "./sample-rows.json";

const query = (rows) => ({
  select: () => ({ execute: async () => rows }),
});

const client = {
  connectors: {
    catalog: {
      CatalogProduct: query(sample.products),
      CatalogImportIssue: query(sample.issues),
    },
  },
};

export const getRayfinClient = async () => client;
export const initializeFabricAuth = async () => ({ isAuthenticated: true });
export const signInWithFabric = async () => ({ isAuthenticated: true });
