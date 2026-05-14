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
import * as iam from 'aws-cdk-lib/aws-iam';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as dynamodb from 'aws-cdk-lib/aws-dynamodb';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Construct } from 'constructs';

export interface ServiceRoleProps {
  serviceName: string;
  l1Bucket?: s3.IBucket;
  l2Bucket?: s3.IBucket;
  tables?: dynamodb.ITable[];
  secrets?: secretsmanager.ISecret[];
}

export function createTaskRole(scope: Construct, props: ServiceRoleProps): iam.Role {
  const role = new iam.Role(scope, `${props.serviceName}TaskRole`, {
    assumedBy: new iam.ServicePrincipal('ecs-tasks.amazonaws.com'),
    description: `Task role for ${props.serviceName}`,
  });

  if (props.l1Bucket) {
    props.l1Bucket.grantReadWrite(role);
  }
  if (props.l2Bucket) {
    props.l2Bucket.grantReadWrite(role);
  }
  for (const table of props.tables ?? []) {
    table.grantReadWriteData(role);
  }
  for (const secret of props.secrets ?? []) {
    secret.grantRead(role);
  }

  role.addManagedPolicy(
    iam.ManagedPolicy.fromAwsManagedPolicyName('service-role/AmazonECSTaskExecutionRolePolicy'),
  );

  return role;
}
