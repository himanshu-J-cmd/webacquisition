import * as cdk from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Orchestrator } from '../lib/constructs/l3/orchestrator';

interface TaskDefinitionResource {
  Properties: {
    Cpu?: string;
    Memory?: string;
    Family: string;
    ContainerDefinitions: {
      Environment: {
        Name: string;
        Value?: string;
      }[];
      Secrets?: {
        Name: string;
      }[];
    }[];
  };
}

test('Orchestrator creates Fargate service with S3/DynamoDB permissions', () => {
  const app = new cdk.App();
  const stack = new cdk.Stack(app, 'OrchestratorStack');
  const vpc = new ec2.Vpc(stack, 'Vpc', { maxAzs: 1 });
  const cluster = new ecs.Cluster(stack, 'Cluster', { vpc });
  const browserServiceSecurityGroup = new ec2.SecurityGroup(stack, 'BrowserServiceSecurityGroup', { vpc });
  const egressProxySecurityGroup = new ec2.SecurityGroup(stack, 'EgressProxySecurityGroup', { vpc });
  const redisSecurityGroup = new ec2.SecurityGroup(stack, 'RedisSecurityGroup', { vpc });
  const l1 = new s3.Bucket(stack, 'L1');
  const l2 = new s3.Bucket(stack, 'L2');
  const locks = new dynamodb.Table(stack, 'Locks', {
    partitionKey: { name: 'domain', type: dynamodb.AttributeType.STRING },
  });
  const jobs = new dynamodb.Table(stack, 'Jobs', {
    partitionKey: { name: 'job_id', type: dynamodb.AttributeType.STRING },
  });
  const tokenUsage = new dynamodb.Table(stack, 'TokenUsage', {
    partitionKey: { name: 'usage_id', type: dynamodb.AttributeType.STRING },
  });
  const apiKeysSecret = new secretsmanager.Secret(stack, 'ApiKeysSecret');
  const jwtSecret = new secretsmanager.Secret(stack, 'JwtSecret');
  const hmacSecret = new secretsmanager.Secret(stack, 'HmacSecret');
  const adminPasswordSecret = new secretsmanager.Secret(stack, 'AdminPasswordSecret');
  const operatorPasswordSecret = new secretsmanager.Secret(stack, 'OperatorPasswordSecret');
  new Orchestrator(stack, 'Orchestrator', {
    cluster,
    allowedDomains: ['*'],
    l1Bucket: l1,
    l2Bucket: l2,
    locksTable: locks,
    jobsTable: jobs,
    tokenUsageTable: tokenUsage,
    apiKeysSecret,
    jwtSecret,
    hmacSecret,
    adminPasswordSecret,
    operatorPasswordSecret,
    browserServiceSecurityGroup,
    egressProxySecurityGroup,
    browserServiceHost: 'browser.local',
    egressProxyHost: 'proxy.local',
    redisSecurityGroup,
    redisUrl: 'redis://redis:6379',
    serviceConnectNamespace: 'web-acquisition-dev.local',
    serviceName: 'orchestrator',
  });

  const template = Template.fromStack(stack);
  template.resourceCountIs('AWS::ECS::Service', 1);
  template.resourceCountIs('AWS::IAM::Role', 2);
  template.hasResourceProperties('AWS::ECS::TaskDefinition', {
    Family: 'orchestratorstack-orchestrator',
    Cpu: '4096',
    Memory: '16384',
  });
  const taskDefinitions = template.findResources('AWS::ECS::TaskDefinition');
  const taskDefinition = (Object.values(taskDefinitions) as TaskDefinitionResource[])[0];
  const container = taskDefinition.Properties.ContainerDefinitions[0];
  const environment = container.Environment;
  expect(environment).toEqual(
    expect.arrayContaining([
      { Name: 'ENVIRONMENT', Value: 'production' },
      { Name: 'ALLOWED_DOMAINS', Value: '["*"]' },
      { Name: 'CRAWL4AI_ISOLATED_SESSIONS', Value: 'true' },
      { Name: 'CRAWL4AI_MAX_BROWSER_SESSIONS', Value: '25' },
      { Name: 'CRAWL4AI_MAX_CONCURRENT_SCRAPES', Value: '25' },
      { Name: 'SCRAPE_SESSION_TTL_SECONDS', Value: '72000' },
      { Name: 'AUDIT_RETENTION_DAYS', Value: '90' },
      { Name: 'ACQUISITION_WINDOW_ENABLED', Value: 'true' },
      { Name: 'ACQUISITION_WINDOW_TIMEZONE', Value: 'Asia/Kolkata' },
      { Name: 'ACQUISITION_WINDOW_PURGE_HOUR', Value: '1' },
      { Name: 'ACQUISITION_WINDOW_PURGE_MINUTE', Value: '30' },
      { Name: 'ACQUISITION_WINDOW_RESUME_HOUR', Value: '9' },
      { Name: 'ACQUISITION_WINDOW_RESUME_MINUTE', Value: '0' },
      { Name: 'METRICS_AUTH_REQUIRED', Value: 'true' },
      { Name: 'APP_ENVELOPE_ENCRYPTION_ENABLED', Value: 'false' },
    ]),
  );
  expect(container.Secrets).toEqual(
    expect.arrayContaining([
      expect.objectContaining({ Name: 'JWT_SECRET_KEY' }),
      expect.objectContaining({ Name: 'JWT_KEY_ID' }),
      expect.objectContaining({ Name: 'HMAC_SECRET' }),
      expect.objectContaining({ Name: 'ADMIN_PASSWORD' }),
      expect.objectContaining({ Name: 'OPERATOR_PASSWORD' }),
      expect.objectContaining({ Name: 'OPENAI_API_KEY' }),
    ]),
  );
  expect(environment).not.toEqual(
    expect.arrayContaining([
      expect.objectContaining({ Name: 'KMS_BACKEND' }),
      expect.objectContaining({ Name: 'KMS_KEY_ID' }),
      expect.objectContaining({ Name: 'KMS_REGION' }),
      expect.objectContaining({ Name: 'ENCRYPTION_KEY' }),
    ]),
  );
  template.hasResourceProperties('AWS::ECS::Service', {
    ServiceName: 'orchestrator',
    ServiceConnectConfiguration: {
      Enabled: true,
      Services: Match.arrayWith([
        Match.objectLike({
          PortName: 'orchestrator-http',
          Timeout: {
            PerRequestTimeoutSeconds: 600,
            IdleTimeoutSeconds: 600,
          },
        }),
      ]),
    },
  });
  template.hasResourceProperties('AWS::CloudWatch::Alarm', {
    AlarmName: 'orchestratorstack-orchestrator-cpu-high',
  });
  template.hasResourceProperties('AWS::CloudWatch::Alarm', {
    AlarmName: 'orchestratorstack-orchestrator-memory-high',
  });
});
