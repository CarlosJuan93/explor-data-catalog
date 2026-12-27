import type { GraphQLBackedConnector } from '@microsoft/rayfin-connector-fabric-graphql';
import type { ConnectorConfig } from '@microsoft/rayfin-connectors';

import { CatalogImportIssue } from './CatalogImportIssue.js';
import { CatalogProduct } from './CatalogProduct.js';

export { CatalogImportIssue } from './CatalogImportIssue.js';
export { CatalogProduct } from './CatalogProduct.js';

export const connectorConfig = {
  connector: 'fabric-sqlanalytics',
  operations: ['read'],
  entities: { CatalogProduct, CatalogImportIssue },
} as const satisfies ConnectorConfig;

export type CatalogSchema = GraphQLBackedConnector<
  { CatalogProduct: typeof CatalogProduct; CatalogImportIssue: typeof CatalogImportIssue },
  typeof connectorConfig
>;
