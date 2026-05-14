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
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import { Template } from 'aws-cdk-lib/assertions';
import { PlatformApiStack } from '../lib/stacks/platform_api_stack';

function makeStack(app: cdk.App) {
  const vpcStack = new cdk.Stack(app, 'VpcStack');
  const vpc = new ec2.Vpc(vpcStack, 'Vpc', { maxAzs: 1 });
  const clusterStack = new cdk.Stack(app, 'ClusterStack');
  const cluster = new ecs.Cluster(clusterStack, 'Cluster', { vpc });
  const secretsStack = new cdk.Stack(app, 'SecretsStack');
  const secret = new secretsmanager.Secret(secretsStack, 'Secret');

  return new PlatformApiStack(app, 'PlatformApiStack', {
    vpc,
    cluster,
    platformSecrets: secret,
    orchestratorServiceHost: 'orchestrator.local',
    redisUrl: 'redis://redis:6379/0',
  });
}

test('PlatformApiStack creates Fargate service and ALB', () => {
  const app = new cdk.App();
  const stack = makeStack(app);
  const template = Template.fromStack(stack);

  template.resourceCountIs('AWS::ECS::Service', 1);
  template.resourceCountIs('AWS::ElasticLoadBalancingV2::LoadBalancer', 1);
});
