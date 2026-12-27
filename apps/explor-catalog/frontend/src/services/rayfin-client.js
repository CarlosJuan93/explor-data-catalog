import { RayfinClient, resolveRayfinConfig } from "@microsoft/rayfin-client";
import { browserSession } from "@microsoft/rayfin-auth";
import { connectorsService } from "@microsoft/rayfin-connectors";
import {
  ensureSignedInWithFabric,
  initEmbeddedAuth,
} from "@microsoft/rayfin-auth-provider-fabric";
import { connectorConfig as catalogConfig } from "../../../rayfin/connectors/catalog/schema";

let client;
let fabricAuthOptions;

export async function getRayfinClient() {
  if (client) return client;

  const resolved = await resolveRayfinConfig({
    apiUrl: import.meta.env.VITE_RAYFIN_API_URL,
    publishableKey: import.meta.env.VITE_RAYFIN_PUBLISHABLE_KEY,
    workspaceId: import.meta.env.VITE_FABRIC_WORKSPACE_ID,
    itemId: import.meta.env.VITE_FABRIC_ITEM_ID,
    portalUrl: import.meta.env.VITE_FABRIC_PORTAL_URL,
  });

  if (!resolved.baseUrl || !resolved.publishableKey) {
    throw new Error("Missing Fabric app configuration. Deploy the Rayfin app before using the catalog.");
  }

  fabricAuthOptions = {
    workspaceId: resolved.runtimeConfig?.workspaceId || import.meta.env.VITE_FABRIC_WORKSPACE_ID,
    projectId: resolved.runtimeConfig?.itemId || import.meta.env.VITE_FABRIC_ITEM_ID,
    fabricPortalUrl: resolved.runtimeConfig?.portalUrl || import.meta.env.VITE_FABRIC_PORTAL_URL,
    tenantId: resolved.runtimeConfig?.tenantId || import.meta.env.VITE_FABRIC_TENANT_ID,
    returnOrigin: window.location.origin,
  };

  client = RayfinClient.create({
    baseUrl: resolved.baseUrl,
    publishableKey: resolved.publishableKey,
    runtimeConfig: resolved.runtimeConfig,
    auth: browserSession({ storage: true }),
    services: {
      connectors: connectorsService({ configs: { catalog: catalogConfig } }),
    },
  });
  return client;
}

export async function initializeFabricAuth() {
  const rayfin = await getRayfinClient();
  const embeddedSession = await initEmbeddedAuth(rayfin.auth, fabricAuthOptions);
  if (embeddedSession) return embeddedSession;

  const session = rayfin.auth.getSession();
  return session.isAuthenticated ? session : null;
}

export function signInWithFabric() {
  if (!client || !fabricAuthOptions) {
    return Promise.reject(new Error("Fabric sign-in is not initialized yet."));
  }
  return ensureSignedInWithFabric(client.auth, fabricAuthOptions);
}
