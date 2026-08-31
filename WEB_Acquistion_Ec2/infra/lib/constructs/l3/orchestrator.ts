import * as cdk from 'aws-cdk-lib';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import * as sns from 'aws-cdk-lib/aws-sns';
import { Construct } from 'constructs';
import {
  BROWSER_SERVICE_PORT,
  EGRESS_PROXY_PORT,
  ORCHESTRATOR_PORT,
  REDIS_PORT,
  SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS,
} from '../../config/constants';
import { OEM_DOMAIN_POLICIES } from '../../config/oem-domain-policy';
import { ORCHESTRATOR_BROWSER_ENV } from '../../config/orchestrator-env';
import { ServiceAlarms } from '../l2/cloudwatch-alarms';
import { EcsServiceConstruct } from '../l2/ecs-service';
import { serviceContainerImage } from '../l2/service-image';

export interface OrchestratorProps {
  cluster: ecs.Cluster;
  allowedDomains: string[];
  l1Bucket: s3.IBucket;
  l2Bucket: s3.IBucket;
  locksTable: dynamodb.ITable;
  jobsTable: dynamodb.ITable;
  tokenUsageTable: dynamodb.ITable;
  apiKeysSecret: secretsmanager.ISecret;
  jwtSecret: secretsmanager.ISecret;
  hmacSecret: secretsmanager.ISecret;
  adminPasswordSecret: secretsmanager.ISecret;
  operatorPasswordSecret: secretsmanager.ISecret;
  browserServiceSecurityGroup: ec2.ISecurityGroup;
  egressProxySecurityGroup: ec2.ISecurityGroup;
  browserServiceHost: string;
  egressProxyHost: string;
  redisSecurityGroup: ec2.ISecurityGroup;
  redisUrl: string;
  serviceConnectNamespace: string;
  serviceName: string;
  vpcSubnets?: ec2.SubnetSelection;
  alertTopic?: sns.ITopic;
}

export class Orchestrator extends Construct {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: OrchestratorProps) {
    super(scope, id);

    // Fargate does not support ecs.LinuxParameters (sharedMemorySize). Chromium uses
    // --disable-dev-shm-usage in orchestrator/browser_config.py instead of /dev/shm tuning.
    // Local docker-compose may set shm_size on the orchestrator service.

    this.serviceConstruct = new EcsServiceConstruct(this, 'Orchestrator', {
      cluster: props.cluster,
      serviceName: props.serviceName,
      image: serviceContainerImage('orchestrator'),
      containerPort: ORCHESTRATOR_PORT,
      appProtocol: ecs.AppProtocol.http,
      cpu: 4096,
      memoryLimitMiB: 16384,
      environment: {
        REDIS_URL: props.redisUrl,
        BROWSER_SERVICE_URL: `http://${props.browserServiceHost}:8002`,
        EGRESS_PROXY_URL: `http://${props.egressProxyHost}:8080`,
        CACHE_BACKEND: 's3',
        ENVIRONMENT: 'production',
        ALLOWED_DOMAINS: JSON.stringify(props.allowedDomains),
        DOMAIN_POLICIES: JSON.stringify(OEM_DOMAIN_POLICIES),
        S3_L1_BUCKET: props.l1Bucket.bucketName,
        S3_L2_BUCKET: props.l2Bucket.bucketName,
        USE_DYNAMODB: 'true',
        DYNAMODB_LOCKS_TABLE: props.locksTable.tableName,
        DYNAMODB_JOBS_TABLE: props.jobsTable.tableName,
        DYNAMODB_TOKEN_USAGE_TABLE: props.tokenUsageTable.tableName,
        USE_SECRETS_MANAGER: 'true',
        LOG_LEVEL: 'INFO',
        METRICS_AUTH_REQUIRED: 'true',
        APP_ENVELOPE_ENCRYPTION_ENABLED: 'false',
        AWS_REGION: cdk.Stack.of(this).region,
        ...(props.alertTopic ? { ALERT_SNS_TOPIC_ARN: props.alertTopic.topicArn } : {}),
        ...ORCHESTRATOR_BROWSER_ENV,
      },
      secrets: {
        JWT_SECRET_KEY: ecs.Secret.fromSecretsManager(props.jwtSecret, 'JWT_SECRET_KEY'),
        JWT_KEY_ID: ecs.Secret.fromSecretsManager(props.jwtSecret, 'JWT_KEY_ID'),
        HMAC_SECRET: ecs.Secret.fromSecretsManager(props.hmacSecret, 'HMAC_SECRET'),
        ADMIN_PASSWORD: ecs.Secret.fromSecretsManager(props.adminPasswordSecret, 'ADMIN_PASSWORD'),
        OPERATOR_PASSWORD: ecs.Secret.fromSecretsManager(props.operatorPasswordSecret, 'OPERATOR_PASSWORD'),
        OPENAI_API_KEY: ecs.Secret.fromSecretsManager(props.apiKeysSecret, 'openai_api_key'),
      },
      vpcSubnets: props.vpcSubnets,
      serviceConnect: {
        advertise: true,
        namespace: props.serviceConnectNamespace,
        perRequestTimeout: cdk.Duration.seconds(SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS),
        idleTimeout: cdk.Duration.seconds(SERVICE_CONNECT_SCRAPE_TIMEOUT_SECONDS),
      },
    });

    props.l1Bucket.grantReadWrite(this.serviceConstruct);
    props.l2Bucket.grantReadWrite(this.serviceConstruct);
    props.locksTable.grantReadWriteData(this.serviceConstruct);
    props.jobsTable.grantReadWriteData(this.serviceConstruct);
    props.tokenUsageTable.grantReadWriteData(this.serviceConstruct);
    props.apiKeysSecret.grantRead(this.serviceConstruct);
    props.alertTopic?.grantPublish(this.serviceConstruct);

    props.browserServiceSecurityGroup.addIngressRule(
      this.serviceConstruct.securityGroup,
      ec2.Port.tcp(BROWSER_SERVICE_PORT),
      'Orchestrator can call browser service',
    );
    props.egressProxySecurityGroup.addIngressRule(
      this.serviceConstruct.securityGroup,
      ec2.Port.tcp(EGRESS_PROXY_PORT),
      'Orchestrator can call egress proxy',
    );
    props.redisSecurityGroup.addIngressRule(this.serviceConstruct.securityGroup, ec2.Port.tcp(REDIS_PORT), 'Orchestrator Redis access');

    new ServiceAlarms(this, 'Alarms', {
      serviceName: props.serviceName,
      service: this.serviceConstruct.service,
    });
  }
}
