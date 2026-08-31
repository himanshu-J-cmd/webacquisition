#!/usr/bin/env node
import * as cdk from 'aws-cdk-lib';
import { ENVIRONMENTS } from '../lib/config/environments';
import { WebAcquisitionPlatformStack } from '../lib/stacks/web-acquisition-platform-stack';

function toEmailList(value: string): string[] {
  return value
    .split(',')
    .map((email) => email.trim())
    .filter(Boolean);
}

const app = new cdk.App();
const envContext: unknown = app.node.tryGetContext('env');
const envName = typeof envContext === 'string' ? envContext : 'dev';
const envConfig = ENVIRONMENTS[envName];
if (!envConfig) {
  throw new Error(`Unknown environment "${envName}". Expected one of: ${Object.keys(ENVIRONMENTS).join(', ')}.`);
}

const env: cdk.Environment = {
  account: envConfig.account,
  region: envConfig.region,
};

const alertEmailsContext: unknown = app.node.tryGetContext('alertEmails');
const alertEmails = typeof alertEmailsContext === 'string' ? toEmailList(alertEmailsContext) : envConfig.alertEmails;

new WebAcquisitionPlatformStack(app, envConfig.stackId, {
  env,
  environmentName: envName,
  stackName: envConfig.stackName,
  retainData: envConfig.retainData,
  apiKeysSecretName: envConfig.apiKeysSecretName,
  allowedDomains: envConfig.allowedDomains,
  domainRateLimits: envConfig.domainRateLimits,
  serviceConnectNamespace: envConfig.serviceConnectNamespace,
  vpcId: envConfig.vpcId,
  certificateArn: envConfig.certificateArn,
  alertEmails,
});

app.synth();
