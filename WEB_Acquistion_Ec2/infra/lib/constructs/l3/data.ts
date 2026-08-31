import * as cdk from 'aws-cdk-lib';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as kms from 'aws-cdk-lib/aws-kms';
import * as s3 from 'aws-cdk-lib/aws-s3';
import { Construct } from 'constructs';

export interface PlatformDataProps {
  retainData?: boolean;
}

export class PlatformData extends Construct {
  public readonly l1Bucket: s3.Bucket;
  public readonly l2Bucket: s3.Bucket;
  public readonly locksTable: dynamodb.Table;
  public readonly jobsTable: dynamodb.Table;
  public readonly tokenUsageTable: dynamodb.Table;
  public readonly dataKey: kms.Key;

  constructor(scope: Construct, id: string, props: PlatformDataProps = {}) {
    super(scope, id);

    const removalPolicy = props.retainData ? cdk.RemovalPolicy.RETAIN : cdk.RemovalPolicy.DESTROY;
    const stackNameLower = cdk.Stack.of(this).stackName.toLowerCase();

    this.dataKey = new kms.Key(this, 'DataKey', {
      alias: `${stackNameLower}-data`,
      enableKeyRotation: true,
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    // L1 action/HTML snapshot cache: SSE-S3 only (no CMK). Payloads are plaintext JSON
    // with readable path keys; app envelope encryption is disabled for L1 in orchestrator.
    this.l1Bucket = new s3.Bucket(this, 'L1CacheBucket', {
      bucketName: `${stackNameLower}-l1-cache`,
      removalPolicy,
      autoDeleteObjects: !props.retainData,
      // OEM L1 HTML + durable audit/ prefix (90-day compliance retention).
      lifecycleRules: [{ expiration: cdk.Duration.days(90) }],
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
      enforceSSL: true,
    });

    this.l2Bucket = new s3.Bucket(this, 'L2CacheBucket', {
      bucketName: `${stackNameLower}-l2-cache`,
      removalPolicy,
      autoDeleteObjects: !props.retainData,
      lifecycleRules: [{ expiration: cdk.Duration.days(30) }],
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.KMS,
      encryptionKey: this.dataKey,
      enforceSSL: true,
    });

    this.locksTable = new dynamodb.Table(this, 'DomainLocksTable', {
      tableName: `${stackNameLower}-domain-locks`,
      partitionKey: { name: 'domain', type: dynamodb.AttributeType.STRING },
      timeToLiveAttribute: 'ttl',
      removalPolicy,
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
    });

    this.jobsTable = new dynamodb.Table(this, 'JobsTable', {
      tableName: `${stackNameLower}-jobs`,
      partitionKey: { name: 'job_id', type: dynamodb.AttributeType.STRING },
      timeToLiveAttribute: 'ttl',
      removalPolicy,
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
    });

    this.tokenUsageTable = new dynamodb.Table(this, 'TokenUsageTable', {
      tableName: `${stackNameLower}-token-usage`,
      partitionKey: { name: 'usage_id', type: dynamodb.AttributeType.STRING },
      timeToLiveAttribute: 'ttl',
      removalPolicy,
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
    });

    new cdk.CfnOutput(this, 'L1BucketName', { value: this.l1Bucket.bucketName });
    new cdk.CfnOutput(this, 'L2BucketName', { value: this.l2Bucket.bucketName });
    new cdk.CfnOutput(this, 'LocksTableName', { value: this.locksTable.tableName });
    new cdk.CfnOutput(this, 'JobsTableName', { value: this.jobsTable.tableName });
    new cdk.CfnOutput(this, 'TokenUsageTableName', { value: this.tokenUsageTable.tableName });
  }
}
