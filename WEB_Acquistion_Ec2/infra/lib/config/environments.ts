import { DomainRateLimitOptions } from '../constructs/l3/egress-proxy';
import { OEM_ALLOWED_DOMAINS } from './allowed-domains';
import { OEM_DOMAIN_RATE_LIMITS } from './domain-rate-limits';

export interface EnvironmentConfig {
  account: string;
  region: string;
  stackId: string;
  stackName: string;
  apiKeysSecretName: string;
  allowedDomains: string[];
  domainRateLimits: Record<string, DomainRateLimitOptions>;
  domainName?: string;
  serviceConnectNamespace: string;
  retainData: boolean;
  vpcId: string;
  certificateArn: string;
  /** Emails subscribed to the block/anti-bot alert SNS topic. Override with `-c alertEmails=a@x,b@y`. */
  alertEmails?: string[];
}

export const ENVIRONMENTS: Record<string, EnvironmentConfig> = {
  dev: {
    account: process.env.CDK_DEFAULT_ACCOUNT || '123456789012',
    region: process.env.CDK_DEFAULT_REGION || 'us-east-1',
    stackId: 'WebAcquisitionPlatformDev',
    stackName: 'web-acquisition-platform-dev',
    apiKeysSecretName: 'web-acquisition-platform-dev-api-keys',
    allowedDomains: [...OEM_ALLOWED_DOMAINS],
    domainRateLimits: { ...OEM_DOMAIN_RATE_LIMITS },
    serviceConnectNamespace: 'web-acquisition-dev.local',
    retainData: false,
    vpcId: process.env.DEV_VPC_ID || 'vpc-00000000000000000',
    certificateArn: process.env.DEV_CERTIFICATE_ARN || 'arn:aws:acm:us-east-1:123456789012:certificate/00000000-0000-0000-0000-000000000000',
    alertEmails: [
      // 'alerts@example.com',
    ],
  },
  prod: {
    account: process.env.CDK_DEFAULT_ACCOUNT || '123456789012',
    region: process.env.CDK_DEFAULT_REGION || 'us-east-1',
    stackId: 'WebAcquisitionPlatformProd',
    stackName: 'web-acquisition-platform-prod',
    apiKeysSecretName: 'web-acquisition-platform-prod-api-keys',
    allowedDomains: [...OEM_ALLOWED_DOMAINS],
    domainRateLimits: { ...OEM_DOMAIN_RATE_LIMITS },
    serviceConnectNamespace: 'web-acquisition-prod.local',
    retainData: true,
    vpcId: process.env.PROD_VPC_ID || 'vpc-00000000000000000',
    certificateArn: process.env.PROD_CERTIFICATE_ARN || 'arn:aws:acm:us-east-1:123456789012:certificate/00000000-0000-0000-0000-000000000000',
  },
};
