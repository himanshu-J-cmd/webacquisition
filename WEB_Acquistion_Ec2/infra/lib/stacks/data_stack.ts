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
import * as cdk from 'aws-cdk-lib';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { APP_NAME } from '../config/constants';

export interface DataStackProps extends cdk.StackProps {
  retainData?: boolean;
}

export class DataStack extends cdk.Stack {
  public readonly l1Bucket: s3.Bucket;
  public readonly l2Bucket: s3.Bucket;
  public readonly locksTable: dynamodb.Table;
  public readonly jobsTable: dynamodb.Table;
  public readonly platformSecrets: secretsmanager.Secret;

  constructor(scope: Construct, id: string, props: DataStackProps = {}) {
    super(scope, id, props);

    const removalPolicy = props.retainData
      ? cdk.RemovalPolicy.RETAIN
      : cdk.RemovalPolicy.DESTROY;

    // ── S3 caches ────────────────────────────────────────────────────────────
    this.l1Bucket = new s3.Bucket(this, 'L1Cache', {
      bucketName: `${cdk.Aws.ACCOUNT_ID}-scraper-l1-cache`,
      removalPolicy,
      autoDeleteObjects: !props.retainData,
      lifecycleRules: [{ expiration: cdk.Duration.days(7) }],
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
    });

    this.l2Bucket = new s3.Bucket(this, 'L2Cache', {
      bucketName: `${cdk.Aws.ACCOUNT_ID}-scraper-l2-cache`,
      removalPolicy,
      autoDeleteObjects: !props.retainData,
      lifecycleRules: [{ expiration: cdk.Duration.days(30) }],
      blockPublicAccess: s3.BlockPublicAccess.BLOCK_ALL,
      encryption: s3.BucketEncryption.S3_MANAGED,
    });

    // ── DynamoDB: domain locks ────────────────────────────────────────────────
    this.locksTable = new dynamodb.Table(this, 'DomainLocks', {
      tableName: 'scraper-domain-locks',
      partitionKey: { name: 'domain', type: dynamodb.AttributeType.STRING },
      timeToLiveAttribute: 'ttl',
      removalPolicy,
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
    });

    // ── DynamoDB: crawl job state ─────────────────────────────────────────────
    this.jobsTable = new dynamodb.Table(this, 'Jobs', {
      tableName: 'scraper-jobs',
      partitionKey: { name: 'job_id', type: dynamodb.AttributeType.STRING },
      timeToLiveAttribute: 'ttl',
      removalPolicy,
      billingMode: dynamodb.BillingMode.PAY_PER_REQUEST,
    });

    // ── Secrets Manager ───────────────────────────────────────────────────────
    this.platformSecrets = new secretsmanager.Secret(this, 'PlatformSecrets', {
      secretName: 'scraper/platform',
      description: 'LLM API keys and site credentials for the scraping platform',
      removalPolicy: cdk.RemovalPolicy.RETAIN,
    });

    new cdk.CfnOutput(this, 'L1BucketName', { value: this.l1Bucket.bucketName });
    new cdk.CfnOutput(this, 'L2BucketName', { value: this.l2Bucket.bucketName });
    new cdk.CfnOutput(this, 'LocksTableName', { value: this.locksTable.tableName });
    new cdk.CfnOutput(this, 'JobsTableName', { value: this.jobsTable.tableName });
  }
}
