import type { GraphQLBackedConnector } from '@microsoft/rayfin-connector-fabric-graphql';
import type { ConnectorConfig } from '@microsoft/rayfin-connectors';

import { CatalogProduct } from './CatalogProduct.js';

export { CatalogProduct } from './CatalogProduct.js';

export const connectorConfig = {
  connector: 'fabric-sqlanalytics',
  operations: ['read'],
  entities: { CatalogProduct },
} as const satisfies ConnectorConfig;

export type CatalogSchema = GraphQLBackedConnector<
  { CatalogProduct: typeof CatalogProduct },
  typeof connectorConfig
>;
