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
import { Construct } from 'constructs';
import { EcsServiceConstruct } from '../constructs/ecs_service';
import { createTaskRole } from '../constructs/iam_role';
import { BROWSER_SERVICE_PORT } from '../config/constants';

export interface BrowserServiceStackProps extends cdk.StackProps {
  vpc: ec2.Vpc;
  cluster: ecs.Cluster;
  egressProxySg: ec2.SecurityGroup;
  egressProxyServiceHost: string;
}

export class BrowserServiceStack extends cdk.Stack {
  public readonly serviceConstruct: EcsServiceConstruct;

  constructor(scope: Construct, id: string, props: BrowserServiceStackProps) {
    super(scope, id, props);

    const taskRole = createTaskRole(this, { serviceName: 'browser-service' });

    this.serviceConstruct = new EcsServiceConstruct(this, 'BrowserService', {
      cluster: props.cluster,
      serviceName: 'browser-service',
      image: ecs.ContainerImage.fromAsset('../', { file: 'browser_service/Dockerfile' }),
      containerPort: BROWSER_SERVICE_PORT,
      taskRole,
      cpu: 1024,
      memoryLimitMiB: 2048,
      environment: {
        EGRESS_PROXY_URL: `http://${props.egressProxyServiceHost}:${BROWSER_SERVICE_PORT}`,
        MAX_SESSIONS: '3',
      },
    });

    // Allow browser-service to call egress-proxy
    this.serviceConstruct.securityGroup.addEgressRule(
      props.egressProxySg,
      ec2.Port.tcp(8080),
      'Call egress proxy',
    );
  }
}
