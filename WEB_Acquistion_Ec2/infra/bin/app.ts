/**
 * Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
 *
 * PROPRIETARY AND CONFIDENTIAL
 * This software is the exclusive property of MOTOR Information Systems and its
 * affiliates. It is protected by copyright law and international treaties.
 * Unauthorized reproduction, distribution, disclosure, reverse engineering, or
 * use of this software, in whole or in part, without the prior written consent
 * of MOTOR Information Systems is strictly prohibited.
 *
 * PRIVACY NOTICE
 * This software may process data about vehicles, dealers, and end users in
 * connection with its operation. All data handling must comply with the MOTOR
 * Information Systems Privacy Policy and applicable privacy laws including GDPR,
 * CCPA, and any other regulations in force in the jurisdiction of use. This
 * software must not be deployed to collect, store, or transmit personal data
 * without appropriate authorisation, data-processing agreements, and security
 * controls. Data subjects retain rights of access, correction, deletion, and
 * portability as required by applicable law.
 *
 * For licensing or privacy inquiries: legal@motorinformationsystems.com
 */
#!/usr/bin/env node
import 'source-map-support/register';
import * as cdk from 'aws-cdk-lib';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import { NetworkingStack } from '../lib/stacks/networking_stack';
import { DataStack } from '../lib/stacks/data_stack';
import { ElastiCacheStack } from '../lib/stacks/elasticache_stack';
import { EgressProxyStack } from '../lib/stacks/egress_proxy_stack';
import { BrowserServiceStack } from '../lib/stacks/browser_service_stack';
import { OrchestratorStack } from '../lib/stacks/orchestrator_stack';
import { PlatformApiStack } from '../lib/stacks/platform_api_stack';
import { ENVIRONMENTS } from '../lib/config/environments';

const app = new cdk.App();
const envName = app.node.tryGetContext('env') ?? 'dev';
const envConfig = ENVIRONMENTS[envName] ?? ENVIRONMENTS['dev'];

const env: cdk.Environment = {
  account: envConfig.account,
  region: envConfig.region,
};

const stackPrefix = `ScrapingPlatform-${envName}`;

// ── Networking ──────────────────────────────────────────────────────────────
const networkingStack = new NetworkingStack(app, `${stackPrefix}-Networking`, { env });

// ── Data (S3, DynamoDB, Secrets) ─────────────────────────────────────────────
const dataStack = new DataStack(app, `${stackPrefix}-Data`, {
  env,
  retainData: envConfig.retainData,
});

// ── ElastiCache (Redis) ───────────────────────────────────────────────────────
const elastiCacheStack = new ElastiCacheStack(app, `${stackPrefix}-ElastiCache`, {
  env,
  vpc: networkingStack.vpc,
});
elastiCacheStack.addDependency(networkingStack);

// ── ECS Cluster (shared across all service stacks) ───────────────────────────
const clusterStack = new cdk.Stack(app, `${stackPrefix}-Cluster`, { env });
const cluster = new ecs.Cluster(clusterStack, 'Cluster', {
  vpc: networkingStack.vpc,
  containerInsights: true,
});
clusterStack.addDependency(networkingStack);

// Firecrawl security group — no public ingress; only orchestrator can reach it
const firecrawlSg = new ec2.SecurityGroup(clusterStack, 'FirecrawlSg', {
  vpc: networkingStack.vpc,
  description: 'Firecrawl — only reachable from orchestrator',
  allowAllOutbound: true,
});

// ── Egress Proxy ──────────────────────────────────────────────────────────────
const egressProxyStack = new EgressProxyStack(app, `${stackPrefix}-EgressProxy`, {
  env,
  vpc: networkingStack.vpc,
  cluster,
  redisUrl: elastiCacheStack.redisUrl,
});
egressProxyStack.addDependency(elastiCacheStack);
egressProxyStack.addDependency(networkingStack);

// ── Browser Service ───────────────────────────────────────────────────────────
const browserServiceStack = new BrowserServiceStack(app, `${stackPrefix}-BrowserService`, {
  env,
  vpc: networkingStack.vpc,
  cluster,
  egressProxySg: egressProxyStack.serviceConstruct.securityGroup,
  egressProxyServiceHost: 'egress-proxy.scraper.local',
});
browserServiceStack.addDependency(egressProxyStack);

// ── Orchestrator ──────────────────────────────────────────────────────────────
const orchestratorStack = new OrchestratorStack(app, `${stackPrefix}-Orchestrator`, {
  env,
  vpc: networkingStack.vpc,
  cluster,
  l1Bucket: dataStack.l1Bucket,
  l2Bucket: dataStack.l2Bucket,
  locksTable: dataStack.locksTable,
  jobsTable: dataStack.jobsTable,
  platformSecrets: dataStack.platformSecrets,
  firecrawlServiceHost: 'firecrawl.scraper.local',
  browserServiceHost: 'browser-service.scraper.local',
  egressProxyHost: 'egress-proxy.scraper.local',
  redisUrl: elastiCacheStack.redisUrl,
  firecrawlSg,
});
orchestratorStack.addDependency(dataStack);
orchestratorStack.addDependency(elastiCacheStack);
orchestratorStack.addDependency(egressProxyStack);
orchestratorStack.addDependency(browserServiceStack);

// ── Platform API ──────────────────────────────────────────────────────────────
const platformApiStack = new PlatformApiStack(app, `${stackPrefix}-PlatformApi`, {
  env,
  vpc: networkingStack.vpc,
  cluster,
  platformSecrets: dataStack.platformSecrets,
  orchestratorServiceHost: 'orchestrator.scraper.local',
  redisUrl: elastiCacheStack.redisUrl,
});
platformApiStack.addDependency(orchestratorStack);
platformApiStack.addDependency(dataStack);
platformApiStack.addDependency(elastiCacheStack);

app.synth();
