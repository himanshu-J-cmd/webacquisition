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
import * as ec2 from 'aws-cdk-lib/aws-ec2';
import * as ecs from 'aws-cdk-lib/aws-ecs';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';
import { EcsServiceConstruct } from '../constructs/ecs_service';
import { createTaskRole } from '../constructs/iam_role';
import { ServiceAlarms } from '../constructs/cloudwatch_alarms';
import { ORCHESTRATOR_PORT, FIRECRAWL_PORT } from '../config/constants';

export interface OrchestratorStackProps extends cdk.StackProps {
  vpc: ec2.Vpc;
  cluster: ecs.Cluster;
  l1Bucket: s3.IBucket;
  l2Bucket: s3.IBucket;
  locksTable: dynamodb.ITable;
  jobsTable: dynamodb.ITable;
  platformSecrets: secretsmanager.ISecret;
  firecrawlServiceHost: string;
  browserServiceHost: string;
  egressProxyHost: string;
  redisUrl: string;
  firecrawlSg: ec2.SecurityGroup;
}

export class OrchestratorStack extends cdk.Stack {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: OrchestratorStackProps) {
    super(scope, id, props);

    const taskRole = createTaskRole(this, {
      serviceName: 'orchestrator',
      l1Bucket: props.l1Bucket,
      l2Bucket: props.l2Bucket,
      tables: [props.locksTable, props.jobsTable],
      secrets: [props.platformSecrets],
    });

    this.serviceConstruct = new EcsServiceConstruct(this, 'Orchestrator', {
      cluster: props.cluster,
      serviceName: 'orchestrator',
      image: ecs.ContainerImage.fromAsset('../', { file: 'orchestrator/Dockerfile' }),
      containerPort: ORCHESTRATOR_PORT,
      taskRole,
      cpu: 512,
      memoryLimitMiB: 1024,
      environment: {
        REDIS_URL: props.redisUrl,
        FIRECRAWL_URL: `http://${props.firecrawlServiceHost}:${FIRECRAWL_PORT}`,
        BROWSER_SERVICE_URL: `http://${props.browserServiceHost}:8002`,
        EGRESS_PROXY_URL: `http://${props.egressProxyHost}:8080`,
        CACHE_BACKEND: 's3',
        S3_L1_BUCKET: props.l1Bucket.bucketName,
        S3_L2_BUCKET: props.l2Bucket.bucketName,
        USE_DYNAMODB: 'true',
        DYNAMODB_LOCKS_TABLE: props.locksTable.tableName,
        DYNAMODB_JOBS_TABLE: props.jobsTable.tableName,
        USE_SECRETS_MANAGER: 'true',
        AWS_REGION: this.region,
      },
    });

    // Orchestrator is the only service that can call Firecrawl
    props.firecrawlSg.addIngressRule(
      this.serviceConstruct.securityGroup,
      ec2.Port.tcp(FIRECRAWL_PORT),
      'Orchestrator -> Firecrawl',
    );

    new ServiceAlarms(this, 'Alarms', {
      serviceName: 'orchestrator',
      service: this.serviceConstruct.service,
    });
  }
}
